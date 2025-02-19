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

    def get_best_performers(queryset, start_date, end_date, limit=5):
        """Get top performing employees based on attendance and work hours"""
        try:
            return queryset.filter(
                date__range=[start_date, end_date]
            ).values(
                'employee_id',
                'employee__name',
                'employee__department__name',
                'employee__img'
            ).annotate(
                attendance_days=Coalesce(Count('id', filter=Q(status='PRESENT')), 0),
                total_work_hours=Coalesce(Sum('work_hours'), 0.0),
                overtime_hours=Coalesce(Sum('overtime_hours'), 0.0),
                late_count=Coalesce(Count('id', filter=Q(status='LATE')), 0),
                absent_count=Coalesce(Count('id', filter=Q(status='ABSENT')), 0)
            ).order_by(
                '-attendance_days',
                '-total_work_hours',
                'late_count',
                'absent_count'
            )[:limit]
        except Exception:
            return []

    def get_overtime_performers(queryset, start_date, end_date, limit=5):
        """Get employees with most overtime hours"""
        try:
            return queryset.filter(
                date__range=[start_date, end_date],
                overtime_hours__gt=0
            ).values(
                'employee_id',
                'employee__name',
                'employee__department__name'
            ).annotate(
                total_overtime=Coalesce(Sum('overtime_hours'), 0.0),
                regular_hours=Coalesce(Sum('work_hours'), 0.0),
                days_with_overtime=Coalesce(Count('id', filter=Q(overtime_hours__gt=0)), 0)
            ).order_by('-total_overtime')[:limit]
        except Exception:
            return []

    class AttendanceStatisticsView(BaseEmployeeView):
        def get(self, request):
            try:
                # Input validatsiya va default qiymatlar
                stats_type = request.GET.get('type', 'today')
                try:
                    month = int(request.GET.get('month', timezone.now().month))
                    year = int(request.GET.get('year', timezone.now().year))
                except (ValueError, TypeError):
                    month = timezone.now().month
                    year = timezone.now().year

                department_id = request.GET.get('department_id')
                branch_id = request.branch_id

                if not branch_id:
                    return ApiResponse.error(
                        {'error': 'Branch ID topilmadi'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Base queryset
                try:
                    queryset = Attendance.objects.filter(
                        employee__branch_id=branch_id
                    ).select_related(
                        'employee',
                        'employee__department'
                    )

                    if department_id:
                        queryset = queryset.filter(
                            employee__department_id=department_id
                        )
                except Exception as query_error:
                    return ApiResponse.error(
                        {'error': f'Queryset xatosi: {str(query_error)}'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )

                # Date ranges
                try:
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
                except Exception as date_error:
                    return ApiResponse.error(
                        {'error': f'Sana xatosi: {str(date_error)}'},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Current period statistics
                current_queryset = queryset.filter(date__range=[start_date, end_date])

                # Get performance statistics
                best_performers = get_best_performers(current_queryset, start_date, end_date)
                overtime_performers = get_overtime_performers(current_queryset, start_date, end_date)

                # Base statistics with safe aggregation
                try:
                    totals = current_queryset.aggregate(
                        total_employees=Coalesce(Count('employee_id', distinct=True), 0),
                        present=Coalesce(Count('id', filter=Q(status='PRESENT')), 0),
                        absent=Coalesce(Count('id', filter=Q(status='ABSENT')), 0),
                        late=Coalesce(Count('id', filter=Q(status='LATE')), 0),
                        total_work_hours=Coalesce(Sum('work_hours'), 0.0)
                    )
                except Exception:
                    totals = {
                        'total_employees': 0,
                        'present': 0,
                        'absent': 0,
                        'late': 0,
                        'total_work_hours': 0.0
                    }

                # Add performance data to totals safely
                totals['best_attendance'] = [{
                    'employee_id': p.get('employee_id'),
                    'img': p.get('employee__img'),
                    'name': p.get('employee__name', ''),
                    'department': p.get('employee__department__name', ''),
                    'attendance_days': p.get('attendance_days', 0),
                    'total_work_hours': float(p.get('total_work_hours', 0)),
                    'overtime_hours': float(p.get('overtime_hours', 0)),
                    'late_count': p.get('late_count', 0),
                    'absent_count': p.get('absent_count', 0)
                } for p in best_performers]

                totals['most_overtime'] = [{
                    'employee_id': p.get('employee_id'),
                    'name': p.get('employee__name', ''),
                    'department': p.get('employee__department__name', ''),
                    'overtime_hours': float(p.get('total_overtime', 0)),
                    'regular_hours': float(p.get('regular_hours', 0)),
                    'days_with_overtime': p.get('days_with_overtime', 0)
                } for p in overtime_performers]

                # Department statistics with safe aggregation
                try:
                    departments = current_queryset.values(
                        'employee__department__name'
                    ).annotate(
                        total_employees=Coalesce(Count('employee_id', distinct=True), 0),
                        present=Coalesce(Count('id', filter=Q(status='PRESENT')), 0),
                        absent=Coalesce(Count('id', filter=Q(status='ABSENT')), 0),
                        total_work_hours=Coalesce(Sum('work_hours'), 0.0)
                    ).order_by('employee__department__name')
                except Exception:
                    departments = []

                # Status statistics with safe counts
                by_status = {
                    'present': totals.get('present', 0),
                    'absent': totals.get('absent', 0),
                    'late': totals.get('late', 0),
                    'overtime': current_queryset.filter(status='OVERTIME').count() or 0
                }

                # Previous period comparison
                try:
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
                        total=Coalesce(Count('id'), 0),
                        present=Coalesce(Count('id', filter=Q(status='PRESENT')), 0),
                        absent=Coalesce(Count('id', filter=Q(status='ABSENT')), 0),
                        late=Coalesce(Count('id', filter=Q(status='LATE')), 0),
                        work_hours=Coalesce(Sum('work_hours'), 0.0)
                    )
                except Exception:
                    prev_stats = {
                        'total': 0,
                        'present': 0,
                        'absent': 0,
                        'late': 0,
                        'work_hours': 0.0
                    }

                # Trend statistics with safe aggregation
                try:
                    trend = queryset.filter(
                        date__range=[trend_start, trend_end]
                    ).annotate(
                        period=TruncDate('date')
                    ).values('period', 'date').annotate(
                        present=Coalesce(Count('id', filter=Q(status='PRESENT')), 0),
                        absent=Coalesce(Count('id', filter=Q(status='ABSENT')), 0),
                        late=Coalesce(Count('id', filter=Q(status='LATE')), 0),
                        work_hours=Coalesce(Sum('work_hours'), 0.0, output_field=DecimalField())
                    ).order_by('date')

                    trend_data = [{
                        'date': item.get('date'),
                        'present': item.get('present', 0),
                        'absent': item.get('absent', 0),
                        'late': item.get('late', 0),
                        'work_hours': float(item.get('work_hours', 0))
                    } for item in trend]
                except Exception:
                    trend_data = []

                # Prepare final response
                try:
                    response = {
                        'totals': AttendanceStatsSerializer(totals).data,
                        'by_department': DepartmentStatsSerializer(departments, many=True).data,
                        'by_status': by_status,
                        'comparison': {
                            'current_period': {
                                'total': totals.get('total_employees', 0),
                                'present': totals.get('present', 0),
                                'absent': totals.get('absent', 0),
                                'late': totals.get('late', 0),
                                'work_hours': float(totals.get('total_work_hours', 0))
                            },
                            'previous_period': prev_stats
                        },
                        'trend': trend_data
                    }
                    return ApiResponse.success(response)
                except Exception as ser_error:
                    return ApiResponse.error(
                        {'error': f'Serializatsiya xatosi: {str(ser_error)}'},
                        status=status.HTTP_500_INTERNAL_SERVER_ERROR
                    )

            except Exception as e:
                return ApiResponse.error(
                    {'error': str(e)},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
