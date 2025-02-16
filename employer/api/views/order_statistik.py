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
                'employee__img',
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
                'employee__img',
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
                'employee__group__name',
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
                'employee__name',
                'employee__img'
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
            # Get all tarifications for this order
            all_tarifications = Tarifications.objects.filter(
                tarification_category__submodel__order_model__order=order
            ).values(
                'id',
                'name',
                'code',
                'summa'
            )

            # Calculate total plan
            total_quantity = float(order.quantity) * all_tarifications.count()

            # Get completed work stats for each tarification
            completed_stats = daily_works.values(
                'tarification_id',
            ).annotate(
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
                worker_count=Cast(
                    Coalesce(Count('employee', distinct=True), Value(0)),
                    IntegerField()
                ),
                work_days=Cast(
                    Coalesce(Count('date', distinct=True), Value(0)),
                    IntegerField()
                )
            ).annotate(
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
            )

            # Get workers data for completed works
            workers_data = daily_works.values(
                'tarification_id',
                'employee_id',
                'employee__name',
                'employee__img',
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
            )

            # Get daily stats for completed works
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
            completed_dict = {stat['tarification_id']: stat for stat in completed_stats}

            for tarif in all_tarifications:
                # Get completed stats if exists, otherwise use defaults
                completed = completed_dict.get(tarif['id'], {
                    'total_production': 0,
                    'total_amount': 0,
                    'worker_count': 0,
                    'work_days': 0,
                    'avg_per_worker': 0,
                    'avg_per_day': 0
                })

                tarif_workers = [w for w in workers_data if w['tarification_id'] == tarif['id']]
                tarif_daily = [d for d in daily_data if d['tarification_id'] == tarif['id']]

                individual_plan = float(order.quantity)
                total_production = float(completed.get('total_production', 0))

                result.append({
                    'id': tarif['id'],
                    'name': tarif['name'],
                    'code': tarif['code'],
                    'summa': float(tarif['summa']),
                    'total_quantity': individual_plan,
                    'total_production': total_production,
                    'total_amount': float(completed.get('total_amount', 0)),
                    'remaining': max(0, individual_plan - total_production),
                    'completion_percentage': round(
                        (total_production / individual_plan * 100)
                        if individual_plan else 0,
                        2
                    ),
                    'worker_count': int(completed.get('worker_count', 0)),
                    'work_days': int(completed.get('work_days', 0)),
                    'avg_per_worker': float(completed.get('avg_per_worker', 0)),
                    'avg_per_day': float(completed.get('avg_per_day', 0)),
                    'workers': tarif_workers,
                    'daily_stats': tarif_daily
                })

            # Calculate totals...
            return {
                "total_plan": total_quantity,
                "total_completed": sum(r['total_production'] for r in result),
                "total_remaining": max(0, total_quantity - sum(r['total_production'] for r in result)),
                "completion_percentage": round(
                    (sum(r['total_production'] for r in result) / total_quantity * 100)
                    if total_quantity else 0,
                    2
                ),
                "tarifications": result,
                "summary": {
                    "total_tarifications": len(result),
                    "total_workers": sum(r['worker_count'] for r in result),
                    "total_production": sum(r['total_production'] for r in result),
                    "total_amount": sum(r['total_amount'] for r in result)
                }
            }

        except Exception as e:
            print(f"Error in tarification stats: {str(e)}")
            return ApiResponse.error(str(e))
