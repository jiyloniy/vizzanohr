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
            try:
                order = Orders.objects.select_related('order_models').get(id=order_id)
            except Orders.DoesNotExist:
                return ApiResponse.error("Order not found", status=404)

            # Xavfsiz sana olish
            try:
                default_start = (
                            order.start_date - timedelta(days=7)).date() if order.start_date else timezone.now().date()
                start_date = request.GET.get('start_date', default_start)
                end_date = request.GET.get('end_date', timezone.now().date())
            except Exception:
                start_date = timezone.now().date()
                end_date = timezone.now().date()

            group_by = request.GET.get('group_by', 'daily')

            try:
                daily_works = DailyWork.objects.filter(
                    tarification__tarification_category__submodel__order_model__order=order,
                    date__range=[start_date, end_date]
                ).select_related(
                    'tarification',
                    'employee',
                    'employee__department',
                    'employee__group'
                )

                # Tarifikatsiyalar soni - None bo'lsa 0
                quantity = Tarifications.objects.filter(
                    tarification_category__submodel__order_model__order=order
                ).count() or 0

                # Plan miqdor - xavfsiz hisoblash
                plan_quantity = float(order.quantity or 0) * quantity

                # Base aggregations with safe defaults
                total_completed = daily_works.aggregate(
                    total=Cast(
                        Coalesce(Sum('quantity'), Value(0)),
                        FloatField()
                    )
                ).get('total', 0) or 0

                total_amount = daily_works.aggregate(
                    total=Cast(
                        Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                        FloatField()
                    )
                ).get('total', 0) or 0

                total_workers = daily_works.aggregate(
                    workers=Cast(
                        Coalesce(Count('employee', distinct=True), Value(0)),
                        IntegerField()
                    )
                ).get('workers', 0) or 0

                # Xavfsiz completion percentage hisoblash
                try:
                    completion_percentage = (float(total_completed) / plan_quantity * 100) if plan_quantity else 0
                    completion_percentage = round(min(max(completion_percentage, 0), 100), 2)
                except (ZeroDivisionError, TypeError):
                    completion_percentage = 0

                # Xavfsiz days_left hisoblash
                try:
                    days_left = (order.end_date - timezone.now()).days if order.end_date else 0
                except (AttributeError, TypeError):
                    days_left = 0

                response = {
                    "order_stats": {
                        "model_quantity": float(order.quantity or 0),
                        "plan": float(plan_quantity),
                        "completed": float(total_completed),
                        "remaining": max(0, float(plan_quantity - total_completed)),
                        "completion_percentage": float(completion_percentage),
                        "total_amount": float(total_amount),
                        "total_workers": int(total_workers),
                        "days_left": int(days_left)
                    },
                    "workers": self._get_worker_stats(daily_works, order) or {
                        "by_production": [],
                        "by_amount": []
                    },
                    "departments": self._get_department_stats(daily_works, order) or {
                        "overall": [],
                        "daily": []
                    },
                    "groups": self._get_group_stats(daily_works) or {
                        "overall": [],
                        "daily": [],
                        "top_workers": []
                    },
                    "trends": self._get_trends(daily_works, group_by) or {
                        "production": [],
                        "by_department": [],
                        "by_group": []
                    },
                    "tarifications": self._get_tarification_stats(daily_works, order) or {
                        "total_plan": 0,
                        "total_completed": 0,
                        "total_remaining": 0,
                        "completion_percentage": 0,
                        "tarifications": [],
                        "summary": {
                            "total_tarifications": 0,
                            "total_workers": 0,
                            "total_production": 0,
                            "total_amount": 0
                        }
                    }
                }

                return ApiResponse.success(response)

            except Exception as e:
                # Xatolik bo'lsa default strukturani qaytarish
                response = {
                    "order_stats": {
                        "model_quantity": 0,
                        "plan": 0,
                        "completed": 0,
                        "remaining": 0,
                        "completion_percentage": 0,
                        "total_amount": 0,
                        "total_workers": 0,
                        "days_left": 0
                    },
                    "workers": {
                        "by_production": [],
                        "by_amount": []
                    },
                    "departments": {
                        "overall": [],
                        "daily": []
                    },
                    "groups": {
                        "overall": [],
                        "daily": [],
                        "top_workers": []
                    },
                    "trends": {
                        "production": [],
                        "by_department": [],
                        "by_group": []
                    },
                    "tarifications": {
                        "total_plan": 0,
                        "total_completed": 0,
                        "total_remaining": 0,
                        "completion_percentage": 0,
                        "tarifications": [],
                        "summary": {
                            "total_tarifications": 0,
                            "total_workers": 0,
                            "total_production": 0,
                            "total_amount": 0
                        }
                    }
                }
                return ApiResponse.success(response)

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
