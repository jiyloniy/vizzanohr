from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Optional

from django.core.cache import cache
from django.db.models import (
    Count, Sum, Avg, Q, Case, When,
    DecimalField
)
from django.db.models.functions import (
    TruncDate, TruncWeek, TruncMonth,
    TruncYear, Coalesce
)
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from employer.models.models import Attendance


class ParallelStatisticsService:
    CACHE_TIMEOUT = 3600  # 1 soat
    MAX_WORKERS = 4  # Parallel ishlaydigan worker lar soni

    def get_branch_full_statistics(
            self,
            branch_id: int,
            date_from: Optional[str] = None,
            date_to: Optional[str] = None,
            interval: str = 'day'
    ) -> Dict:
        """Filialning to'liq statistikasini parallel hisoblash"""

        cache_key = f"branch_full_stats_{branch_id}_{date_from}_{date_to}_{interval}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        # Base queryset
        base_queryset = self._get_base_queryset(branch_id, date_from, date_to)

        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            # Parallel tasks
            general_future = executor.submit(
                self._calculate_general_stats, base_queryset.all()
            )
            trends_future = executor.submit(
                self._calculate_trend_stats, base_queryset.all(), interval
            )
            departments_future = executor.submit(
                self._calculate_departments_stats, base_queryset.all()
            )
            groups_future = executor.submit(
                self._calculate_groups_stats, base_queryset.all()
            )
            performance_future = executor.submit(
                self._calculate_performance_stats, base_queryset.all()
            )

            # Natijalarni kutib olish
            result = {
                'general_statistics': general_future.result(),
                'trend_statistics': trends_future.result(),
                'department_statistics': departments_future.result(),
                'group_statistics': groups_future.result(),
                'performance_statistics': performance_future.result()
            }

        # Cache ga saqlash
        cache.set(cache_key, result, self.CACHE_TIMEOUT)
        return result

    def get_department_statistics(
            self,
            department_id: int,
            date_from: Optional[str] = None,
            date_to: Optional[str] = None,
            interval: str = 'day'
    ) -> Dict:
        """Bo'lim statistikasini parallel hisoblash"""

        cache_key = f"dept_stats_{department_id}_{date_from}_{date_to}_{interval}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        base_queryset = Attendance.objects.filter(
            employee__department_id=department_id
        ).select_related('employee', 'employee__group')

        if date_from:
            base_queryset = base_queryset.filter(date__gte=date_from)
        if date_to:
            base_queryset = base_queryset.filter(date__lte=date_to)

        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            dept_general_future = executor.submit(
                self._calculate_department_general, base_queryset.all()
            )
            dept_trends_future = executor.submit(
                self._calculate_department_trends, base_queryset.all(), interval
            )
            groups_stats_future = executor.submit(
                self._calculate_department_groups, base_queryset.all()
            )
            employees_stats_future = executor.submit(
                self._calculate_department_employees, base_queryset.all()
            )

            result = {
                'general_statistics': dept_general_future.result(),
                'trend_statistics': dept_trends_future.result(),
                'group_statistics': groups_stats_future.result(),
                'employee_statistics': employees_stats_future.result()
            }

        cache.set(cache_key, result, self.CACHE_TIMEOUT)
        return result

    def get_group_statistics(
            self,
            group_id: int,
            date_from: Optional[str] = None,
            date_to: Optional[str] = None
    ) -> Dict:
        """Guruh statistikasini hisoblash"""

        cache_key = f"group_stats_{group_id}_{date_from}_{date_to}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        base_queryset = Attendance.objects.filter(
            employee__group_id=group_id
        ).select_related('employee')

        if date_from:
            base_queryset = base_queryset.filter(date__gte=date_from)
        if date_to:
            base_queryset = base_queryset.filter(date__lte=date_to)

        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            group_general_future = executor.submit(
                self._calculate_group_general, base_queryset.all()
            )
            group_trends_future = executor.submit(
                self._calculate_group_trends, base_queryset.all()
            )
            group_employees_future = executor.submit(
                self._calculate_group_employees, base_queryset.all()
            )

            result = {
                'general_statistics': group_general_future.result(),
                'trend_statistics': group_trends_future.result(),
                'employee_statistics': group_employees_future.result()
            }

        cache.set(cache_key, result, self.CACHE_TIMEOUT)
        return result

    def get_employee_statistics(
            self,
            employee_id: int,
            date_from: Optional[str] = None,
            date_to: Optional[str] = None
    ) -> Dict:
        """Xodim statistikasini hisoblash"""

        cache_key = f"employee_stats_{employee_id}_{date_from}_{date_to}"
        cached_data = cache.get(cache_key)
        if cached_data:
            return cached_data

        base_queryset = Attendance.objects.filter(
            employee_id=employee_id
        ).select_related('employee', 'employee__department', 'employee__group')

        if date_from:
            base_queryset = base_queryset.filter(date__gte=date_from)
        if date_to:
            base_queryset = base_queryset.filter(date__lte=date_to)

        with ThreadPoolExecutor(max_workers=self.MAX_WORKERS) as executor:
            employee_general_future = executor.submit(
                self._calculate_employee_general, base_queryset.all()
            )
            employee_trends_future = executor.submit(
                self._calculate_employee_trends, base_queryset.all()
            )
            employee_detailed_future = executor.submit(
                self._calculate_employee_detailed, base_queryset.all()
            )

            result = {
                'general_statistics': employee_general_future.result(),
                'trend_statistics': employee_trends_future.result(),
                'detailed_statistics': employee_detailed_future.result()
            }

        cache.set(cache_key, result, self.CACHE_TIMEOUT)
        return result

    def _get_base_queryset(self, branch_id, date_from, date_to):
        """Base queryset with filters"""
        queryset = Attendance.objects.filter(
            employee__branch_id=branch_id
        ).select_related(
            'employee',
            'employee__department',
            'employee__group'
        )

        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)

        return queryset

    # Calculation methods...
    def _calculate_general_stats(self, queryset):
        """Umumiy statistika"""
        return queryset.aggregate(
            total_employees=Count('employee_id', distinct=True),
            total_attendance=Count('id'),
            present_count=Count('id', filter=Q(status='PRESENT')),
            absent_count=Count('id', filter=Q(status='ABSENT')),
            late_count=Count('id', filter=Q(status='LATE')),
            overtime_count=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Coalesce(Sum('work_hours'), 0),
            total_overtime_hours=Coalesce(Sum('overtime_hours'), 0),
            avg_work_hours=Coalesce(Avg('work_hours'), 0),
            efficiency_rate=Case(
                When(total_attendance=0, then=0),
                default=Count('id', filter=Q(status='PRESENT')) * 100.0 / Count('id'),
                output_field=DecimalField()
            )
        )

    def _calculate_trend_stats(self, queryset, interval):
        """Trend statistikasi"""
        trunc_func = {
            'day': TruncDate('date'),
            'week': TruncWeek('date'),
            'month': TruncMonth('date'),
            'year': TruncYear('date')
        }[interval]

        return list(queryset.annotate(
            period=trunc_func
        ).values('period').annotate(
            total=Count('id'),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            work_hours=Coalesce(Sum('work_hours'), 0),
            overtime_hours=Coalesce(Sum('overtime_hours'), 0)
        ).order_by('period'))

    # API Views


class BranchStatisticsView(APIView):
    """
    Filial statistikasi uchun API

    GET /api/v1/statistics/branch/{branch_id}/
    """

    def get(self, request, branch_id):
        try:
            date_from = request.GET.get('date_from')
            date_to = request.GET.get('date_to')
            interval = request.GET.get('interval', 'day')

            service = ParallelStatisticsService()
            statistics = service.get_branch_full_statistics(
                branch_id=branch_id,
                date_from=date_from,
                date_to=date_to,
                interval=interval
            )

            return Response(statistics)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class DepartmentStatisticsView(APIView):
    """
    Bo'lim statistikasi uchun API

    GET /api/v1/statistics/department/{department_id}/
    """

    def get(self, request, department_id):
        try:
            date_from = request.GET.get('date_from')
            date_to = request.GET.get('date_to')
            interval = request.GET.get('interval', 'day')

            service = ParallelStatisticsService()
            statistics = service.get_department_statistics(
                department_id=department_id,
                date_from=date_from,
                date_to=date_to,
                interval=interval
            )

            return Response(statistics)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class GroupStatisticsView(APIView):
    """
    Guruh statistikasi uchun API

    GET /api/v1/statistics/group/{group_id}/
    """

    def get(self, request, group_id):
        try:
            date_from = request.GET.get('date_from')
            date_to = request.GET.get('date_to')

            service = ParallelStatisticsService()
            statistics = service.get_group_statistics(
                group_id=group_id,
                date_from=date_from,
                date_to=date_to
            )

            return Response(statistics)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class EmployeeStatisticsView(APIView):
    """
    Xodim statistikasi uchun API

    GET /api/v1/statistics/employee/{employee_id}/
    """

    def get(self, request, employee_id):
        try:
            date_from = request.GET.get('date_from')
            date_to = request.GET.get('date_to')

            service = ParallelStatisticsService()
            statistics = service.get_employee_statistics(
                employee_id=employee_id,
                date_from=date_from,
                date_to=date_to
            )

            return Response(statistics)
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
