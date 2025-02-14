from datetime import datetime, timedelta

from django.db.models import Count, Sum, Q
from django.db.models.fields import DecimalField
from django.db.models.functions import TruncDate, Coalesce
from django.utils import timezone
from rest_framework import status, serializers

from employer.api.response import ApiResponse
from employer.api.views.views import BaseEmployeeView
from employer.models.models import Attendance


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
        - type: Davr turi (today/month/year) default=today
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
                total_employees=Count('employee_id', distinct=True),
                present=Count('id', filter=Q(status='PRESENT')),
                absent=Count('id', filter=Q(status='ABSENT')),
                late=Count('id', filter=Q(status='LATE')),
                total_work_hours=Sum('work_hours')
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
