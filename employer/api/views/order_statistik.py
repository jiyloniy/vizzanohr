from datetime import timedelta

from django.contrib.postgres.aggregates import ArrayAgg
from django.db.models import (
    Count, Sum, Q, F, Case, When, Value, FloatField, IntegerField, ExpressionWrapper
)
from django.db.models.functions import (
    TruncDate, TruncWeek, TruncMonth,
    Coalesce, Cast, JSONObject
)
from django.utils import timezone

from employer.api.response import ApiResponse
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import Orders, DailyWork, Tarifications


class OrderAnalyticsView(BaseEmployeeView):
    def get(self, request, order_id):
        try:
            order = Orders.objects.get(id=order_id)
            start_date = request.GET.get('start_date',
                                         (order.start_date - timedelta(days=7)).date())
            end_date = request.GET.get('end_date', timezone.now().date())
            group_by = request.GET.get('group_by', 'daily')

            daily_works = DailyWork.objects.filter(
                tarification__tarification_category__submodel__order_model__order=order,
                date__range=[start_date, end_date]
            )

            # Tarifikatsiyalar soni
            quantity = Tarifications.objects.filter(
                tarification_category__submodel__order_model__order=order
            ).count()

            # Plan miqdor
            plan_quantity = float(order.quantity) * quantity

            # Base aggregations
            total_completed = daily_works.aggregate(
                total=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                )
            )['total']

            total_amount = daily_works.aggregate(
                total=Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                )
            )['total']

            total_workers = daily_works.aggregate(
                workers=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                )
            )['workers']

            response = {
                "order_stats": {
                    "model_quantity": float(order.quantity),
                    "plan": plan_quantity,
                    "completed": float(total_completed),
                    "remaining": max(0, plan_quantity - float(total_completed)),
                    "completion_percentage": round(
                        (float(total_completed) / plan_quantity * 100)
                        if plan_quantity else 0, 2
                    ),
                    "total_amount": float(total_amount),
                    "total_workers": int(total_workers),
                    "days_left": (order.end_date.date() - timezone.now().date()).days
                },
                "workers": self._get_worker_stats(daily_works, order),
                "departments": self._get_department_stats(daily_works, order),
                "groups": self._get_group_stats(daily_works),
                "trends": self._get_trends(daily_works, group_by),
                "tarifications": self._get_tarification_stats(daily_works, order)
            }

            return ApiResponse.success(response)
        except Orders.DoesNotExist:
            return ApiResponse.error("Order not found", status=404)
        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_worker_stats(self, daily_works, order):
        """Ishchilar statistikasi"""
        try:
            # Plan miqdor
            quantity = Tarifications.objects.filter(
                tarification_category__submodel__order_model__order=order
            ).count()
            plan_quantity = float(order.quantity) * quantity

            # Common annotations
            worker_annotations = {
                'total_production': Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                'total_amount': Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                'work_days': Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                )
            }

            # Top by production with completion percentage
            top_by_production = daily_works.values(
                'employee_id',
                'employee__name',
                'employee__department__name',
                'employee__group__name'
            ).annotate(
                **worker_annotations,
                avg_daily=ExpressionWrapper(
                    Cast(F('total_production'), FloatField()) /
                    Cast(F('work_days'), FloatField()),
                    output_field=FloatField()
                ),
                completion_percentage=Case(
                    When(
                        total_production__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_production'), FloatField()) * 100.0 /
                            Value(plan_quantity),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('-total_production')[:10]

            # Top by amount
            top_by_amount = daily_works.values(
                'employee_id',
                'employee__name',
                'employee__department__name',
                'employee__group__name'
            ).annotate(
                **worker_annotations,
                completion_percentage=Case(
                    When(
                        total_production__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_production'), FloatField()) * 100.0 /
                            Value(plan_quantity),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('-total_amount')[:10]

            return {
                "by_production": list(top_by_production),
                "by_amount": list(top_by_amount)
            }
        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_department_stats(self, daily_works, order):
        """Bo'limlar statistikasi"""
        try:
            # Plan miqdor
            quantity = Tarifications.objects.filter(
                tarification_category__submodel__order_model__order=order
            ).count()
            plan_quantity = float(order.quantity) * quantity

            # Base annotations
            dept_annotations = {
                'total_production': Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                'total_amount': Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                'worker_count': Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                ),
                'work_days': Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                ),
                'completion_percentage': Case(
                    When(
                        total_production__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_production'), FloatField()) * 100.0 /
                            Value(plan_quantity),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            }

            # Overall stats
            overall_stats = daily_works.values(
                'employee__department_id',
                'employee__department__name'
            ).annotate(**dept_annotations).order_by('-total_production')

            # Daily stats
            daily_stats = daily_works.values(
                'employee__department_id',
                'employee__department__name',
                'date'
            ).annotate(
                production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                amount=Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                workers=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                ),
                daily_completion=Case(
                    When(
                        production__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('production'), FloatField()) * 100.0 /
                            Value(plan_quantity),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('date')

            return {
                "overall": list(overall_stats),
                "daily": list(daily_stats)
            }
        except Exception as e:
            return ApiResponse.error(str(e), 500)

    def _get_group_stats(self, daily_works):
        """Guruhlar statistikasi"""
        try:
            # Base annotations for groups
            group_annotations = {
                'total_production': Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                'total_amount': Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                'worker_count': Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                ),
                'work_days': Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                )
            }

            # Overall stats
            overall_stats = daily_works.values(
                'employee__group_id',
                'employee__group__name'
            ).annotate(
                **group_annotations,
                avg_per_worker=Case(
                    When(
                        worker_count__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_production'), FloatField()) /
                            Cast(F('worker_count'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                avg_amount_per_worker=Case(
                    When(
                        worker_count__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_amount'), FloatField()) /
                            Cast(F('worker_count'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                attendance_rate=Case(
                    When(
                        work_days__gt=0,
                        then=ExpressionWrapper(
                            Cast(
                                Coalesce(
                                    Count(
                                        'employee',
                                        filter=Q(employee__attendances__status='PRESENT'),
                                        distinct=True
                                    ),
                                    Value(0)
                                ),
                                FloatField()
                            ) * 100.0 / Cast(F('work_days'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('-total_production')

            # Daily stats
            daily_stats = daily_works.values(
                'employee__group_id',
                'employee__group__name',
                'date'
            ).annotate(
                production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                amount=Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                workers=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                )
            ).order_by('date')

            # Top workers in groups
            top_workers = daily_works.values(
                'employee__group_id',
                'employee__group__name',
                'employee_id',
                'employee__name'
            ).annotate(
                **group_annotations,
                avg_daily=Case(
                    When(
                        work_days__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('total_production'), FloatField()) /
                            Cast(F('work_days'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('-total_production')

            return {
                "overall": list(overall_stats),
                "daily": list(daily_stats),
                "top_workers": list(top_workers)
            }
        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_trends(self, daily_works, group_by):
        """Trendlar"""
        try:
            date_trunc = {
                'daily': TruncDate('date'),
                'weekly': TruncWeek('date'),
                'monthly': TruncMonth('date')
            }[group_by]

            # Base annotations for trends
            trend_annotations = {
                'production': Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                'amount': Cast(
                    Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                    FloatField()
                ),
                'workers': Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                )
            }

            # Production trend
            production_trend = daily_works.annotate(
                period=date_trunc
            ).values('period').annotate(
                **trend_annotations,
                avg_per_worker=Case(
                    When(
                        workers__gt=0,
                        then=ExpressionWrapper(
                            Cast(F('production'), FloatField()) /
                            Cast(F('workers'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('period')

            # Department trend
            department_trend = daily_works.annotate(
                period=date_trunc
            ).values(
                'period',
                'employee__department__name'
            ).annotate(**trend_annotations).order_by('period')

            # Group trend
            group_trend = daily_works.annotate(
                period=date_trunc
            ).values(
                'period',
                'employee__group__name'
            ).annotate(**trend_annotations).order_by('period')

            return {
                "production": list(production_trend),
                "by_department": list(department_trend),
                "by_group": list(group_trend)
            }
        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_tarification_stats(self, daily_works, order):
        """Order bo'yicha tarifikatsiyalar statistikasi"""
        try:
            # Get total plan quantity (order.quantity * number of tarifications)
            total_quantity = float(order.quantity) * Tarifications.objects.filter(
                tarification_category__submodel__order_model__order=order
            ).count()

            # Get all tarifications for this order with related models
            tarification_stats = daily_works.values(
                'tarification_id',
                'tarification__name',
                'tarification__code',
                'tarification__summa',
            ).annotate(
                # Total production and amount
                total_production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                total_amount=ExpressionWrapper(
                    Cast(
                        Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                        FloatField()
                    ),
                    output_field=FloatField()
                ),
                # Workers stats
                worker_count=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                ),
                work_days=Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                )
            ).annotate(
                # Average per worker
                avg_per_worker=Case(
                    When(
                        worker_count__gt=0,
                        then=ExpressionWrapper(
                            F('total_production') / Cast(F('worker_count'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                # Average per day
                avg_per_day=Case(
                    When(
                        work_days__gt=0,
                        then=ExpressionWrapper(
                            F('total_production') / Cast(F('work_days'), FloatField()),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).order_by('-total_production')

            # Get workers data separately to avoid type mixing
            workers_data = daily_works.values(
                'tarification_id',
                'employee_id',
                'employee__name',
                'employee__department__name',
                'employee__group__name'
            ).annotate(
                production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                amount=ExpressionWrapper(
                    Cast(
                        Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                        FloatField()
                    ),
                    output_field=FloatField()
                ),
                work_days=Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                )
            ).order_by('-production')

            # Get daily stats separately
            daily_data = daily_works.values(
                'tarification_id',
                'date'
            ).annotate(
                production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                amount=ExpressionWrapper(
                    Cast(
                        Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                        FloatField()
                    ),
                    output_field=FloatField()
                ),
                workers=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                )
            ).order_by('date')

            # Combine all data
            result = []
            for stat in tarification_stats:
                tarif_workers = [w for w in workers_data if w['tarification_id'] == stat['tarification_id']]
                tarif_daily = [d for d in daily_data if d['tarification_id'] == stat['tarification_id']]

                # Individual tarification plan (order.quantity)
                individual_plan = float(order.quantity)

                result.append({
                    'id': stat['tarification_id'],
                    'name': stat['tarification__name'],
                    'code': stat['tarification__code'],
                    'summa': float(stat['tarification__summa']),
                    'total_quantity': individual_plan,  # har bir tarifikatsiya uchun plan
                    'total_production': float(stat['total_production']),
                    'total_amount': float(stat['total_amount']),
                    'remaining': max(0, individual_plan - float(stat['total_production'])),
                    'completion_percentage': round(
                        (float(stat['total_production']) / individual_plan * 100)
                        if individual_plan else 0,
                        2
                    ),
                    'worker_count': int(stat['worker_count']),
                    'work_days': int(stat['work_days']),
                    'avg_per_worker': float(stat['avg_per_worker']),
                    'avg_per_day': float(stat['avg_per_day']),
                    'workers': tarif_workers,
                    'daily_stats': tarif_daily
                })

            # Calculate overall stats
            total_completed = daily_works.aggregate(
                total=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                )
            )['total']

            # Calculate summary
            total_stats = daily_works.aggregate(
                total_production=Cast(
                    Coalesce(Sum('quantity'), Value(0)),
                    FloatField()
                ),
                total_amount=ExpressionWrapper(
                    Cast(
                        Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                        FloatField()
                    ),
                    output_field=FloatField()
                ),
                total_workers=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                )
            )

            return {
                "total_plan": total_quantity,
                "total_completed": float(total_completed),
                "total_remaining": max(0, total_quantity - float(total_completed)),
                "completion_percentage": round(
                    (float(total_completed) / total_quantity * 100)
                    if total_quantity else 0,
                    2
                ),
                "tarifications": result,
                "summary": {
                    "total_tarifications": len(result),
                    "total_workers": int(total_stats['total_workers']),
                    "total_production": float(total_stats['total_production']),
                    "total_amount": float(total_stats['total_amount'])
                }
            }

        except Exception as e:
            print(f"Error in tarification stats: {str(e)}")
            return ApiResponse.error(str(e))
