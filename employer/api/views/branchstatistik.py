from datetime import datetime, timedelta

from django.db.models import Count, Sum, Q, Avg, F
from django.db.models.fields import DecimalField, IntegerField
from django.db.models.functions import TruncDate, Coalesce
from django.utils import timezone
from rest_framework import status, serializers

from employer.api.response import ApiResponse
from employer.api.views.views import BaseEmployeeView
from employer.models.models import Attendance, Group


class AttendanceStatsSerializer(serializers.Serializer):
    total_employees = serializers.IntegerField()
    present = serializers.IntegerField()
    absent = serializers.IntegerField()
    late = serializers.IntegerField()
    total_work_hours = serializers.FloatField()
    best_attendance = serializers.ListField(child=serializers.DictField())  # Top performers
    most_overtime = serializers.ListField(child=serializers.DictField())  # Most overtime


class DepartmentStatsSerializer(serializers.Serializer):
    name = serializers.CharField(source='employee__department__name')
    total_employees = serializers.IntegerField()
    present = serializers.IntegerField()
    absent = serializers.IntegerField()
    total_work_hours = serializers.FloatField()


def get_best_performers(queryset, start_date, end_date, limit=5):
    """Get top performing employees based on attendance and work hours"""
    return queryset.filter(
        date__range=[start_date, end_date]
    ).values(
        'employee_id',
        'employee__name',
        'employee__department__name',
        'employee__img'
    ).annotate(
        attendance_days=Count('id', filter=Q(status='PRESENT')),
        total_work_hours=Sum('work_hours'),
        overtime_hours=Sum('overtime_hours'),
        late_count=Count('id', filter=Q(status='LATE')),
        absent_count=Count('id', filter=Q(status='ABSENT'))
    ).order_by(
        '-attendance_days',
        '-total_work_hours',
        'late_count',
        'absent_count'
    ).all()


def get_overtime_performers(queryset, start_date, end_date, limit=5):
    """Get employees with most overtime hours"""
    return queryset.filter(
        date__range=[start_date, end_date],
        overtime_hours__gt=0
    ).values(
        'employee_id',
        'employee__name',
        'employee__department__name'
    ).annotate(
        total_overtime=Sum('overtime_hours'),
        regular_hours=Sum('work_hours'),
        days_with_overtime=Count('id', filter=Q(overtime_hours__gt=0))
    ).order_by('-total_overtime')[:limit]


class AttendanceStatisticsView(BaseEmployeeView):
    """
    Davomat statistikasi

    GET /api/v1/statistics/attendance/

    Query params:
        - tyepe: Davr turi (today/month/year) default=today
        - month: Oy raqami (1-12)
        - year: Yil (2024)
        - department_id: Bo'lim ID si (optional)
    """

    def get(self, request):
        try:
            stats_type = request.GET.get('type', 'today')
            month = int(request.GET.get('month', timezone.now().month))
            year = int(request.GET.get('year', timezone.now().year))
            department_id = request.GET.get('department_id')

            # Base queryset
            queryset = Attendance.objects.filter(
                employee__branch_id=request.branch_id
            )

            # Department filter
            if department_id:
                queryset = queryset.filter(
                    employee__department_id=department_id
                )

            # Date range for trend
            if stats_type == 'today':
                start_date = timezone.now().date()
                end_date = start_date
                trend_start = start_date - timedelta(days=7)
                trend_end = start_date
            elif stats_type == 'month':
                start_date = datetime(year, month, 1).date()
                if month == 12:
                    end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
                else:
                    end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
                trend_start = start_date
                trend_end = end_date
            else:  # year
                start_date = datetime(year, 1, 1).date()
                end_date = datetime(year, 12, 31).date()
                trend_start = start_date
                trend_end = end_date

            # Current period statistics
            current_queryset = queryset.filter(date__range=[start_date, end_date])

            # Get performance statistics
            best_performers = get_best_performers(current_queryset, start_date, end_date)
            overtime_performers = get_overtime_performers(current_queryset, start_date, end_date)

            # Base statistics
            totals = current_queryset.aggregate(
                total_employees=Count('employee_id', distinct=True,filter=~Q(status='ABSENT')),
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                late=Count('id', filter=Q(status='LATE')),
                total_work_hours=Sum('work_hours')
            )
            totals_employees = current_queryset.aggregate(
                total_employees = Count('employee_id', distinct=True,filter=~Q(status='ABSENT'))
            )

            # Add performance data to totals
            totals['best_attendance'] = [{
                'employee_id': p['employee_id'],
                'img':p['employee__img'] or None,
                'name': p['employee__name'],
                'department': p['employee__department__name'],
                'attendance_days': p['attendance_days'],
                'total_work_hours': float(p['total_work_hours'] or 0),
                'overtime_hours': float(p['overtime_hours'] or 0),
                'late_count': p['late_count'],
                'absent_count': p['absent_count']
            } for p in best_performers]

            totals['most_overtime'] = [{
                'employee_id': p['employee_id'],
                'name': p['employee__name'],
                'department': p['employee__department__name'],
                'overtime_hours': float(p['total_overtime'] or 0),
                'regular_hours': float(p['regular_hours'] or 0),
                'days_with_overtime': p['days_with_overtime']
            } for p in overtime_performers]

            # Department statistics
            departments = current_queryset.values(
                'employee__department__name'
            ).annotate(
                total_employees=Count('employee_id', distinct=True),
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                total_work_hours=Sum('work_hours')
            ).order_by('employee__department__name')

            # Status statistics
            by_status = {
                'present': totals['present'],
                'absent': totals['absent'],
                'late': totals['late'],
                'overtime': current_queryset.filter(status='OVERTIME').count()
            }

            # Previous period comparison
            if stats_type == 'month':
                if month == 1:
                    prev_month = 12
                    prev_year = year - 1
                else:
                    prev_month = month - 1
                    prev_year = year
                prev_start = datetime(prev_year, prev_month, 1).date()
                if prev_month == 12:
                    prev_end = datetime(prev_year + 1, 1, 1).date() - timedelta(days=1)
                else:
                    prev_end = datetime(prev_year, prev_month + 1, 1).date() - timedelta(days=1)
            else:
                prev_start = start_date - timedelta(days=1)
                prev_end = prev_start

            prev_queryset = queryset.filter(date__range=[prev_start, prev_end])
            prev_stats = prev_queryset.aggregate(
                total=Count('id'),
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                late=Count('id', filter=Q(status='LATE')),
                work_hours=Sum('work_hours')
            )

            # Trend statistics
            trend = queryset.filter(
                date__range=[trend_start, trend_end]
            ).annotate(
                period=TruncDate('date')
            ).values('period', 'date').annotate(
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                late=Count('id', filter=Q(status='LATE')),
                work_hours=Coalesce(Sum('work_hours'), 0, output_field=DecimalField())
            ).order_by('date')

            trend_data = [{
                'date': item['date'],
                'present': item['present'],
                'absent': item['absent'],
                'late': item['late'],
                'work_hours': item['work_hours']
            } for item in trend]

            response = {
                'totals': AttendanceStatsSerializer(totals).data,
                'by_department': DepartmentStatsSerializer(departments, many=True).data,
                'by_status': by_status,
                'comparison': {
                    'current_period': {
                        'total': totals['total_employees'],
                        'present': totals['present'],
                        'absent': totals['absent'],
                        'late': totals['late'],
                        'work_hours': totals['total_work_hours']
                    },
                    'previous_period': prev_stats
                },
                'trend': trend_data
            }
            return ApiResponse.success(response)

        except Exception as e:
            return ApiResponse.error(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )



class GroupStatisticsView(BaseEmployeeView):
    """
    Patoklar bo'yicha davomat statistikasi

    GET /api/v1/statistics/group-attendance/

    Query params:
        - type: Davr turi (today/month/year) default=today
        - month: Oy raqami (1-12)
        - year: Yil (2024)
        - group_id: Patok ID si (optional)
    """

    def get(self, request):
        try:
            stats_type = request.GET.get('type', 'today')
            month = int(request.GET.get('month', timezone.now().month))
            year = int(request.GET.get('year', timezone.now().year))
            department_id = request.GET.get('department_id')
            group_id = request.GET.get('group_id')

            # Date range for stats
            if stats_type == 'today':
                start_date = timezone.now().date()
                end_date = start_date
                trend_start = start_date - timedelta(days=7)
                trend_end = start_date
            elif stats_type == 'month':
                start_date = datetime(year, month, 1).date()
                if month == 12:
                    end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
                else:
                    end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
                trend_start = start_date
                trend_end = end_date
            else:  # year
                start_date = datetime(year, 1, 1).date()
                end_date = datetime(year, 12, 31).date()
                trend_start = start_date
                trend_end = end_date

            # Base queryset
            queryset = Attendance.objects.filter(
                date__range=[start_date, end_date]
            )

            # Department filter
            if department_id:
                queryset = queryset.filter(
                    employee__department_id=department_id
                )

            # Group filter
            if group_id:
                queryset = queryset.filter(
                    employee__group_id=group_id
                )

            # Overall statistics
            overall_stats = self.get_overall_statistics(queryset)

            # Group statistics
            group_stats = self.get_group_statistics(queryset)

            # Department statistics
            department_stats = self.get_department_statistics(queryset)

            # Daily statistics for trends
            daily_trends = self.get_daily_trends(queryset, trend_start, trend_end)

            # Top performers
            top_performers = self.get_top_performers(queryset)

            # Previous period comparison
            comparison = self.get_comparison_data(stats_type, year, month, queryset.model)

            response = {
                'overall': overall_stats,
                'by_group': group_stats,
                'by_department': department_stats,
                'top_performers': top_performers,
                'daily_trends': daily_trends,
                'comparison': comparison
            }

            return ApiResponse.success(response)

        except Exception as e:
            import traceback
            traceback.print_exc()
            return ApiResponse.error(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def get_overall_statistics(self, queryset):
        """Umumiy davomat statistikasini olish"""
        total_stats = queryset.aggregate(
            total_employees=Count('employee', distinct=True),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Sum('work_hours'),
            total_overtime_hours=Sum('overtime_hours')
        )

        # Attendance rate calculation
        total_records = total_stats['present'] + total_stats['absent'] + total_stats['late'] + total_stats['overtime']
        attendance_rate = 0
        if total_records > 0:
            attendance_rate = round(
                (total_stats['present'] + total_stats['late'] + total_stats['overtime']) / total_records * 100, 2
            )

        return {
            'total_employees': total_stats['total_employees'] or 0,
            'present': total_stats['present'] or 0,
            'absent': total_stats['absent'] or 0,
            'late': total_stats['late'] or 0,
            'overtime': total_stats['overtime'] or 0,
            'total_work_hours': float(total_stats['total_work_hours'] or 0),
            'total_overtime_hours': float(total_stats['total_overtime_hours'] or 0),
            'attendance_rate': attendance_rate
        }

    def get_group_statistics(self, queryset):
        """Guruhlar bo'yicha davomat statistikasini olish"""
        groups = queryset.values(
            'employee__department_id',
            'employee__department__name',
            'employee__group_id',
            'employee__group__name'
        ).annotate(
            total_employees=Count('employee', distinct=True),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Sum('work_hours'),
            total_overtime_hours=Sum('overtime_hours')
        ).filter(
            employee__group__isnull=False
        ).order_by('employee__group__name')

        group_stats = []
        for group in groups:
            # Calculate attendance rate for this group
            total_records = group['present'] + group['absent'] + group['late'] + group['overtime']
            attendance_rate = 0
            if total_records > 0:
                attendance_rate = round(
                    (group['present'] + group['late'] + group['overtime']) / total_records * 100, 2
                )

            group_stats.append({
                'department_id': group['employee__department_id'],
                'department_name': group['employee__department__name'],
                'group_id': group['employee__group_id'],
                'group_name': group['employee__group__name'],
                'total_employees': group['total_employees'] or 0,
                'present': group['present'] or 0,
                'absent': group['absent'] or 0,
                'late': group['late'] or 0,
                'overtime': group['overtime'] or 0,
                'total_work_hours': float(group['total_work_hours'] or 0),
                'total_overtime_hours': float(group['total_overtime_hours'] or 0),
                'attendance_rate': attendance_rate
            })

        return group_stats

    def get_department_statistics(self, queryset):
        """Bo'limlar bo'yicha davomat statistikasini olish"""
        departments = queryset.values(
            'employee__department_id',
            'employee__department__name'
        ).annotate(
            total_employees=Count('employee', distinct=True),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Sum('work_hours'),
            total_overtime_hours=Sum('overtime_hours')
        ).filter(
            employee__department__isnull=False
        ).order_by('employee__department__name')

        department_stats = []
        for dept in departments:
            # Calculate attendance rate for this department
            total_records = dept['present'] + dept['absent'] + dept['late'] + dept['overtime']
            attendance_rate = 0
            if total_records > 0:
                attendance_rate = round(
                    (dept['present'] + dept['late'] + dept['overtime']) / total_records * 100, 2
                )

            department_stats.append({
                'department_id': dept['employee__department_id'],
                'department_name': dept['employee__department__name'],
                'total_employees': dept['total_employees'] or 0,
                'present': dept['present'] or 0,
                'absent': dept['absent'] or 0,
                'late': dept['late'] or 0,
                'overtime': dept['overtime'] or 0,
                'total_work_hours': float(dept['total_work_hours'] or 0),
                'total_overtime_hours': float(dept['total_overtime_hours'] or 0),
                'attendance_rate': attendance_rate
            })

        return department_stats

    def get_daily_trends(self, queryset, start_date, end_date):
        """Kunlik trendlar statistikasini olish"""
        daily_trends = Attendance.objects.filter(
            date__range=[start_date, end_date]
        ).values('date').annotate(
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            work_hours=Sum('work_hours'),
            overtime_hours=Sum('overtime_hours')
        ).order_by('date')

        return [{
            'date': trend['date'],
            'present': trend['present'],
            'absent': trend['absent'],
            'late': trend['late'],
            'overtime': trend['overtime'],
            'work_hours': float(trend['work_hours'] or 0),
            'overtime_hours': float(trend['overtime_hours'] or 0)
        } for trend in daily_trends]

    def get_top_performers(self, queryset):
        """Eng yaxshi ko'rsatkichli xodimlarni olish"""
        # Get top 5 employees by attendance (most present days)
        top_attendance = queryset.values(
            'employee_id',
            'employee__name',
            'employee__img'
        ).annotate(
            present_days=Count('id', filter=Q(status='PRESENT')),
            work_hours=Sum('work_hours'),
            overtime_hours=Sum('overtime_hours')
        ).order_by('-present_days')[:5]

        # Get top 5 employees by overtime hours
        top_overtime = queryset.values(
            'employee_id',
            'employee__name',
            'employee__img'
        ).annotate(
            overtime_days=Count('id', filter=Q(status='OVERTIME')),
            overtime_hours=Sum('overtime_hours')
        ).filter(
            overtime_hours__gt=0
        ).order_by('-overtime_hours')[:5]

        # Get top 5 employees by work hours
        top_workhours = queryset.values(
            'employee_id',
            'employee__name',
            'employee__img'
        ).annotate(
            work_hours=Sum('work_hours')
        ).order_by('-work_hours')[:5]

        return {
            'top_attendance': [{
                'employee_id': emp['employee_id'],
                'name': emp['employee__name'],
                'img': emp['employee__img'] or None,
                'present_days': emp['present_days'],
                'work_hours': float(emp['work_hours'] or 0),
                'overtime_hours': float(emp['overtime_hours'] or 0)
            } for emp in top_attendance],

            'top_overtime': [{
                'employee_id': emp['employee_id'],
                'name': emp['employee__name'],
                'img': emp['employee__img'] or None,
                'overtime_days': emp['overtime_days'],
                'overtime_hours': float(emp['overtime_hours'] or 0)
            } for emp in top_overtime],

            'top_workhours': [{
                'employee_id': emp['employee_id'],
                'name': emp['employee__name'],
                'img': emp['employee__img'] or None,
                'work_hours': float(emp['work_hours'] or 0)
            } for emp in top_workhours]
        }

    def get_comparison_data(self, stats_type, year, month, model):
        """Oldingi davr bilan solishtirib ko'rsatadigan ma'lumotlarni olish"""
        # Current period dates are already established in main method
        if stats_type == 'today':
            current_date = timezone.now().date()
            previous_date = current_date - timedelta(days=1)

            current_data = model.objects.filter(date=current_date)
            previous_data = model.objects.filter(date=previous_date)

        elif stats_type == 'month':
            if month == 1:
                prev_month = 12
                prev_year = year - 1
            else:
                prev_month = month - 1
                prev_year = year

            # Current month
            current_start = datetime(year, month, 1).date()
            if month == 12:
                current_end = datetime(year + 1, 1, 1).date() - timedelta(days=1)
            else:
                current_end = datetime(year, month + 1, 1).date() - timedelta(days=1)

            # Previous month
            prev_start = datetime(prev_year, prev_month, 1).date()
            if prev_month == 12:
                prev_end = datetime(prev_year + 1, 1, 1).date() - timedelta(days=1)
            else:
                prev_end = datetime(prev_year, prev_month + 1, 1).date() - timedelta(days=1)

            current_data = model.objects.filter(date__range=[current_start, current_end])
            previous_data = model.objects.filter(date__range=[prev_start, prev_end])

        else:  # year
            current_year_start = datetime(year, 1, 1).date()
            current_year_end = datetime(year, 12, 31).date()

            prev_year_start = datetime(year - 1, 1, 1).date()
            prev_year_end = datetime(year - 1, 12, 31).date()

            current_data = model.objects.filter(date__range=[current_year_start, current_year_end])
            previous_data = model.objects.filter(date__range=[prev_year_start, prev_year_end])

        # Get stats for both periods
        current_stats = current_data.aggregate(
            total_employees=Count('employee', distinct=True),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Sum('work_hours'),
            total_overtime_hours=Sum('overtime_hours')
        )

        previous_stats = previous_data.aggregate(
            total_employees=Count('employee', distinct=True),
            present=Count('id', filter=Q(status='PRESENT')),
            absent=Count('id', filter=Q(status='ABSENT')),
            late=Count('id', filter=Q(status='LATE')),
            overtime=Count('id', filter=Q(status='OVERTIME')),
            total_work_hours=Sum('work_hours'),
            total_overtime_hours=Sum('overtime_hours')
        )

        # Calculate percentage changes
        changes = {}
        for key in current_stats.keys():
            current_val = current_stats[key] or 0
            prev_val = previous_stats[key] or 0

            if isinstance(current_val, (int, float)) and isinstance(prev_val, (int, float)):
                if key in ['total_work_hours', 'total_overtime_hours']:
                    current_val = float(current_val)
                    prev_val = float(prev_val)

                if prev_val > 0:
                    change_pct = round((current_val - prev_val) / prev_val * 100, 2)
                else:
                    change_pct = 100 if current_val > 0 else 0

                changes[key] = change_pct

        return {
            'current': {
                'total_employees': current_stats['total_employees'] or 0,
                'present': current_stats['present'] or 0,
                'absent': current_stats['absent'] or 0,
                'late': current_stats['late'] or 0,
                'overtime': current_stats['overtime'] or 0,
                'total_work_hours': float(current_stats['total_work_hours'] or 0),
                'total_overtime_hours': float(current_stats['total_overtime_hours'] or 0)
            },
            'previous': {
                'total_employees': previous_stats['total_employees'] or 0,
                'present': previous_stats['present'] or 0,
                'absent': previous_stats['absent'] or 0,
                'late': previous_stats['late'] or 0,
                'overtime': previous_stats['overtime'] or 0,
                'total_work_hours': float(previous_stats['total_work_hours'] or 0),
                'total_overtime_hours': float(previous_stats['total_overtime_hours'] or 0)
            },
            'changes': changes
        }