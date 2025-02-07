from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Dict, List

from django.core.cache import cache
from django.db.models import (
    Count, Sum, Avg, F, Q, Case, When, Value,
    FloatField, ExpressionWrapper, DecimalField
)
from django.db.models.functions import (
    TruncDate, TruncHour, TruncWeek, TruncMonth,
    TruncYear, Coalesce, ExtractHour
)

from employer.models.models import Attendance
class BranchStatisticsService:
    """Filial statistikasi service - Parallel hisoblash bilan"""

    CACHE_TIMEOUT = 360  # 1 soat
    MAX_WORKERS = 4  # Parallel worker lar soni

    def get_branch_dashboard(self, branch_id: int) -> Dict:
        """
        Dashboard ma'lumotlarini parallel ravishda hisoblash.

        ThreadPoolExecutor orqali 4 ta asosiy statistikani
        parallel ravishda hisoblaydi:
        1. Overview - Umumiy ko'rsatkichlar
        2. Status - Status bo'yicha taqsimot
        3. Hours - Ish soatlari tahlili
        4. Today - Bugungi trend
        """
        # Cache check
        cache_key = f"branch_dashboard_{branch_id}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        # Parallel hisoblash
        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            futures = {
                'overview': executor.submit(self.get_branch_overview, branch_id),
                'status': executor.submit(self.get_status_distribution, branch_id),
                'hours': executor.submit(self.get_hours_analysis, branch_id),
                'today': executor.submit(self.get_today_trend, branch_id)
            }

            # Barcha natijalarni kutib olish
            results = {
                key: future.result()
                for key, future in futures.items()
            }

        # Cache ga saqlash
        cache.set(cache_key, results, self.CACHE_TIMEOUT)
        return results

    def get_branch_trends(
            self,
            branch_id: int,
            interval: str,
            start_date: str,
            end_date: str
    ) -> Dict:
        """
        Trendlarni parallel hisoblash

        ThreadPoolExecutor orqali 3 ta trend statistikani
        parallel hisoblaydi:
        1. Attendance - Davomat trend
        2. Hours - Ish soatlari trend
        3. Efficiency - Samaradorlik trend
        """
        cache_key = f"branch_trends_{branch_id}_{interval}_{start_date}_{end_date}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            futures = {
                'attendance': executor.submit(
                    self._calculate_attendance_trend,
                    branch_id, interval, start_date, end_date
                ),
                'hours': executor.submit(
                    self._calculate_hours_trend,
                    branch_id, interval, start_date, end_date
                ),
                'efficiency': executor.submit(
                    self._calculate_efficiency_trend,
                    branch_id, interval, start_date, end_date
                )
            }

            results = {
                key: future.result()
                for key, future in futures.items()
            }

        cache.set(cache_key, results, self.CACHE_TIMEOUT)
        return results

    def _calculate_attendance_trend(
            self, branch_id: int,
            interval: str,
            start_date: str,
            end_date: str
    ) -> List:
        """Davomat trendini hisoblash"""
        trunc_func = {
            'day': TruncDate('date'),
            'week': TruncWeek('date'),
            'month': TruncMonth('date'),
            'year': TruncYear('date')
        }[interval]

        return list(
            Attendance.objects.filter(
                employee__branch_id=branch_id,
                date__range=[start_date, end_date]
            ).annotate(
                period=trunc_func
            ).values('period').annotate(
                total=Count('id'),
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                late=Count('id', filter=Q(status='LATE')),
                efficiency=Case(
                    When(total=0, then=Value(0.0)),
                    default=ExpressionWrapper(
                        F('present') * 100.0 / F('total'),
                        output_field=FloatField()
                    )
                )
            ).order_by('period')
        )

    def _calculate_hours_trend(
            self, branch_id: int,
            interval: str,
            start_date: str,
            end_date: str
    ) -> List:
        """Ish soatlari trendini hisoblash"""
        trunc_func = {
            'day': TruncDate('date'),
            'week': TruncWeek('date'),
            'month': TruncMonth('date'),
            'year': TruncYear('date')
        }[interval]

        return list(
            Attendance.objects.filter(
                employee__branch_id=branch_id,
                date__range=[start_date, end_date]
            ).annotate(
                period=trunc_func
            ).values('period').annotate(
                work_hours=Coalesce(Sum('work_hours'), Value(0)),
                overtime_hours=Coalesce(Sum('overtime_hours'), Value(0)),
                avg_hours=Coalesce(Avg('work_hours'), Value(0))
            ).order_by('period')
        )

    def get_branch_overview(self, branch_id: int) -> Dict:
        """
        Branch umumiy statistikasi

        Returns:
            {
                "total_employees": 150,         # Jami xodimlar
                "present_today": 130,           # Bugun kelganlar
                "absent_today": 10,             # Bugun kelmaganlar
                "late_today": 5,                # Kechikkanlar
                "working_now": 125,             # Hozir ishlovchilar
                "total_hours_today": 910.5,     # Bugungi jami soatlar
                "efficiency_rate": 92.5         # Samaradorlik (%)
            }
        """
        today = datetime.now().date()

        cache_key = f"branch_overview_{branch_id}_{today}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        queryset = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date=today
        ).select_related('employee')

        overview = queryset.aggregate(
            total_employees=Count('employee_id', distinct=True),
            present_today=Count('id', filter=Q(status='PRESENT')),
            absent_today=Count('id', filter=Q(status='ABSENT')),
            late_today=Count('id', filter=Q(status='LATE')),
            working_now=Count('id', filter=Q(
                status__in=['PRESENT', 'LATE'],
                check_out__isnull=True
            )),
            total_hours_today=Coalesce(
                Sum('work_hours'),
                Value(0),
                output_field=DecimalField(max_digits=10, decimal_places=2)
            )
        )

        # Samaradorlik hisoblash
        total = overview['total_employees']
        if total > 0:
            overview['efficiency_rate'] = round(
                (overview['present_today'] / total) * 100,
                2
            )
        else:
            overview['efficiency_rate'] = 0.0

        # Cache ga saqlash - 5 minut
        cache.set(cache_key, overview, 300)

        return overview

    def get_status_distribution(self, branch_id: int) -> Dict:
        """
        Status bo'yicha taqsimot

        Returns:
            {
                "by_status": {              # Status bo'yicha sonlar
                    "present": 130,
                    "absent": 10,
                    "late": 5,
                    "overtime": 15
                },
                "percentages": {            # Foizlar
                    "present": 81.25,
                    "absent": 6.25,
                    "late": 3.125,
                    "overtime": 9.375
                },
                "trends": {                 # O'tgan hafta bilan taqqoslash
                    "present": 5.2,         # 5.2% ko'p
                    "absent": -2.1,         # 2.1% kam
                    "late": 0.5,           # 0.5% ko'p
                    "overtime": 1.2         # 1.2% ko'p
                }
            }
        """
        today = datetime.now().date()
        week_ago = today - timedelta(days=7)

        cache_key = f"status_distribution_{branch_id}_{today}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        # Bugungi status lar
        today_stats = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date=today
        ).aggregate(
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total=Count('id')
        )

        # O'tgan hafta statistikasi
        last_week_stats = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date=week_ago
        ).aggregate(
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total=Count('id')
        )

        result = {
            'by_status': {
                'present': today_stats['present'],
                'absent': today_stats['absent'],
                'late': today_stats['late'],
                'overtime': today_stats['overtime']
            }
        }

        # Foizlarni hisoblash
        total = today_stats['total']
        if total > 0:
            result['percentages'] = {
                key: round((value / total) * 100, 2)
                for key, value in result['by_status'].items()
            }
        else:
            result['percentages'] = {
                key: 0 for key in result['by_status'].keys()
            }

        # Trendlarni hisoblash
        last_week_total = last_week_stats['total']
        if last_week_total > 0:
            result['trends'] = {}
            for key in result['by_status'].keys():
                last_week_percentage = (last_week_stats[key] / last_week_total) * 100
                today_percentage = result['percentages'][key]
                result['trends'][key] = round(
                    today_percentage - last_week_percentage,
                    2
                )
        else:
            result['trends'] = {
                key: 0 for key in result['by_status'].keys()
            }

        # Cache ga saqlash - 5 minut
        cache.set(cache_key, result, 300)

        return result

    def get_hours_analysis(self, branch_id: int) -> Dict:
        today = datetime.now().date()

        cache_key = f"hours_analysis_{branch_id}_{today}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        # Base queryset
        queryset = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date=today
        )

        # Umumiy statistika
        summary = queryset.aggregate(
            total_hours=Coalesce(
                Sum('work_hours'),
                Value(0),
                output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            total_overtime=Coalesce(
                Sum('overtime_hours'),
                Value(0),
                output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            total_employees=Count('employee_id', distinct=True),
            present_employees=Count(
                'id',
                filter=Q(status='PRESENT'),
                distinct=True
            )
        )

        # O'rtacha kunlik soatlarni alohida hisoblash
        daily_hours = queryset.values('date').annotate(
            daily=Coalesce(
                Avg('work_hours'),
                Value(0),
                output_field=DecimalField(max_digits=5, decimal_places=2)
            )
        ).aggregate(
            avg_daily_hours=Coalesce(
                Avg('daily'),
                Value(0),
                output_field=DecimalField(max_digits=5, decimal_places=2)
            )
        )
        summary['avg_daily_hours'] = daily_hours['avg_daily_hours']

        # Samaradorlikni hisoblash
        if summary['total_employees'] > 0:
            summary['efficiency_rate'] = round(
                (summary['present_employees'] / summary['total_employees']) * 100,
                2
            )
        else:
            summary['efficiency_rate'] = 0.0

        # Soatlar bo'yicha taqsimot
        hours_distribution = list(queryset.annotate(
            hour=ExtractHour('check_in')
        ).values('hour').annotate(
            count=Count('id')
        ).order_by('hour'))

        # Soatlar uchun foizlarni hisoblash
        total_entries = sum(h['count'] for h in hours_distribution)
        if total_entries > 0:
            for hour in hours_distribution:
                hour['percentage'] = round(
                    (hour['count'] / total_entries) * 100,
                    2
                )
        else:
            for hour in hours_distribution:
                hour['percentage'] = 0

        # Bo'limlar bo'yicha statistika
        departments = queryset.values(
            'employee__department__name'
        ).annotate(
            total_hours=Coalesce(
                Sum('work_hours'),
                Value(0),
                output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            total_employees=Count('employee_id', distinct=True),
            present_employees=Count('id', filter=Q(status='PRESENT'), distinct=True)
        ).order_by('-total_hours')

        # Bo'limlar uchun o'rtacha soatlarni alohida hisoblash
        for dept in departments:
            dept_hours = queryset.filter(
                employee__department__name=dept['employee__department__name']
            ).values('date').annotate(
                daily=Coalesce(
                    Avg('work_hours'),
                    Value(0),
                    output_field=DecimalField(max_digits=5, decimal_places=2)
                )
            ).aggregate(
                avg_hours=Coalesce(
                    Avg('daily'),
                    Value(0),
                    output_field=DecimalField(max_digits=5, decimal_places=2)
                )
            )
            dept['avg_hours'] = dept_hours['avg_hours']

            # Samaradorlikni hisoblash
            if dept['total_employees'] > 0:
                dept['efficiency'] = round(
                    (dept['present_employees'] / dept['total_employees']) * 100,
                    2
                )
            else:
                dept['efficiency'] = 0

        result = {
            'summary': summary,
            'by_hour': hours_distribution,
            'departments': list(departments)
        }

        # Cache ga saqlash - 5 minut
        cache.set(cache_key, result, 300)

        return result
    def _calculate_efficiency_trend(
            self, branch_id: int,
            interval: str,
            start_date: str,
            end_date: str
    ) -> List:
        """Samaradorlik trendini hisoblash"""
        trunc_func = {
            'day': TruncDate('date'),
            'week': TruncWeek('date'),
            'month': TruncMonth('date'),
            'year': TruncYear('date')
        }[interval]

        return list(
            Attendance.objects.filter(
                employee__branch_id=branch_id,
                date__range=[start_date, end_date]
            ).annotate(
                period=trunc_func
            ).values('period').annotate(
                efficiency=Case(
                    When(id__count=0, then=Value(0.0)),
                    default=ExpressionWrapper(
                        Count('id', filter=Q(status='PRESENT')) * 100.0 /
                        Count('id'),
                        output_field=FloatField()
                    )
                ),
                on_time_rate=Case(
                    When(id__count=0, then=Value(0.0)),
                    default=ExpressionWrapper(
                        Count('id', filter=Q(status='PRESENT')) * 100.0 /
                        Count('id'),
                        output_field=FloatField()
                    )
                )
            ).order_by('period')
        )

    def get_today_trend(self, branch_id: int) -> List:
        """Bugungi trend - Har soat uchun"""
        today = datetime.now().date()

        return list(
            Attendance.objects.filter(
                employee__branch_id=branch_id,
                date=today
            ).annotate(
                hour=TruncHour('check_in')
            ).values('hour').annotate(
                total=Count('id'),
                present=Count('id', filter=Q(status='PRESENT')),
                late=Count('id', filter=Q(status='LATE'))
            ).order_by('hour')
        )
