from datetime import timedelta
from statistics import mean
from typing import Optional

from django.db import models
from django.db.models import (
    Count, Sum, Q, F, Case, When, Value, Window,
    Avg, StdDev, Min, Max, FloatField,
    BooleanField, ExpressionWrapper
)
from django.db.models.functions import (
    TruncDate, TruncWeek, TruncMonth,
    ExtractHour, Coalesce,
    PercentRank, Cast
)
from django.utils import timezone
from rest_framework import serializers, status

from employer.api.response import ApiResponse
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import Orders, DailyWork


class FrameSpec:
    """
    Window Frame Specification
    """

    def __init__(self, start: Optional[int] = None, end: Optional[int] = None):
        self.start = start
        self.end = end

    def __str__(self) -> str:
        """Returns SQL ROWS BETWEEN expression"""
        if self.start is None and self.end is None:
            return ""

        if self.start is None:
            start_expr = "UNBOUNDED PRECEDING"
        elif self.start == 0:
            start_expr = "CURRENT ROW"
        elif self.start > 0:
            start_expr = f"{self.start} FOLLOWING"
        else:
            start_expr = f"{abs(self.start)} PRECEDING"

        if self.end is None:
            end_expr = "UNBOUNDED FOLLOWING"
        elif self.end == 0:
            end_expr = "CURRENT ROW"
        elif self.end > 0:
            end_expr = f"{self.end} FOLLOWING"
        else:
            end_expr = f"{abs(self.end)} PRECEDING"

        return f"ROWS BETWEEN {start_expr} AND {end_expr}"


class First:
    """
    Returns first value in window frame
    """

    def __init__(self, expression: str):
        self.expression = expression

    def resolve_expression(self, *args, **kwargs):
        """Returns SQL FIRST_VALUE expression"""
        return f"FIRST_VALUE({self.expression})"


class Last:
    """
    Returns last value in window frame
    """

    def __init__(self, expression: str):
        self.expression = expression

    def resolve_expression(self, *args, **kwargs):
        """Returns SQL LAST_VALUE expression"""
        return f"LAST_VALUE({self.expression})"


class OrderAnalyticsSerializer(serializers.Serializer):
    """Order analytics uchun serializer"""
    order_info = serializers.DictField()
    production_analysis = serializers.DictField()
    workforce_analysis = serializers.DictField()
    tarification_analysis = serializers.DictField()
    predictive_analysis = serializers.DictField()
    organizational_analysis = serializers.DictField()


class OrderAnalyticsView(BaseEmployeeView):
    """
    Order bo'yicha kengaytirilgan tahlil

    GET /api/v1/analytics/order/<order_id>/

    Query params:
        - start_date: Boshlang'ich sana (YYYY-MM-DD)
        - end_date: Tugash sana (YYYY-MM-DD)
        - group_by: Guruhlash (daily/weekly/monthly)
        - department_id: Bo'lim ID (optional)
        - group_id: Guruh ID (optional)
    """

    def get(self, request, order_id):
        try:
            # Asosiy filterlar
            order = Orders.objects.get(id=order_id)
            start_date = request.GET.get('start_date',
                                         (order.start_date - timedelta(days=7)).date())
            end_date = request.GET.get('end_date', timezone.now().date())
            group_by = request.GET.get('group_by', 'daily')
            department_id = request.GET.get('department_id')
            group_id = request.GET.get('group_id')
            print(111111111111111111111)
            # Base querysets
            daily_works = DailyWork.objects.filter(
                tarification__tarification_category__submodel__order_model__order=order,
                date__range=[start_date, end_date]
            )

            if department_id:
                daily_works = daily_works.filter(employee__department_id=department_id)
            if group_id:
                daily_works = daily_works.filter(employee__group_id=group_id)

            # Order ma'lumotlari
            order_info = {
                'id': order.id,
                'name': order.name,
                'quantity': order.quantity,
                'start_date': order.start_date,
                'end_date': order.end_date,
                'status': order.status,
                'branch': order.branch.name if order.branch else None,
                'models': []  # Modellar uchun bo'sh array
            }
            order_models = order.order_models.select_related('model').all()
            for order_model in order_models:
                order_info['models'].append({
                    'id': order_model.model.id,
                    'name': order_model.model.name
                })
            print('utdi ')

            # 1. Ishlab chiqarish tahlili
            # overall_stats = self._get_overall_stats(order, daily_works)
            # print('asdasdad', overall_stats)
            # a = self._get_production_trends(daily_works, group_by),
            # print(a,'_get_production_trends')
            # efficiency_metrics= self._get_efficiency_metrics(daily_works),
            # print(efficiency_metrics,'efficiency_metrics')
            # quality_metrics= self._get_quality_metrics(daily_works),
            # print(quality_metrics,'quality_metrics')
            # resource_utilization = self._get_resource_utilization(daily_works)
            # print(resource_utilization, "resource_utilization")
            print(self._get_overall_stats(order, daily_works))
            print('\n')
            print(self._get_production_trends(daily_works, group_by))
            print('\n')
            print(self._get_efficiency_metrics(daily_works))
            print('\n')
            print(self._get_quality_metrics(daily_works))
            print('\n')
            print(self._get_resource_utilization(daily_works))
            production_analysis = {
                "overall_stats": self._get_overall_stats(order, daily_works),
                "production_trends": self._get_production_trends(daily_works, group_by),
                "efficiency_metrics": self._get_efficiency_metrics(daily_works),
                "quality_metrics": self._get_quality_metrics(daily_works),
                "resource_utilization": self._get_resource_utilization(daily_works)
            }
            print(2222222222222222)
            # 2. Ishchilar tahlili
            print( self._get_worker_performance(daily_works))
            print('\n\n\n\n\n\n\n\t')
            print(self._get_team_productivity(daily_works))
            print('\n\n\n\n\n\n\n\t')
            workforce_analysis = {
                "worker_performance": self._get_worker_performance(daily_works),
                "team_productivity": self._get_team_productivity(daily_works),
                "attendance_impact": self._get_attendance_impact(daily_works),
                "skill_distribution": self._get_skill_distribution(daily_works),
                "workload_analysis": self._get_workload_analysis(daily_works)
            }
            print(333333333333333)

            # 3. Tarifikatsiya tahlili

            tarification_analysis = {
                "tarification_performance": self._get_tarification_performance(daily_works),
                "cost_analysis": self._get_cost_analysis(daily_works),
                "complexity_metrics": self._get_complexity_metrics(daily_works),
                "efficiency_by_tarification": self._get_efficiency_by_tarification(daily_works)
            }
            print(444444444444444444)
            # 4. Prognoz va tahlil
            predictive_analysis = {
                "completion_forecast": self._get_completion_forecast(order, daily_works),
                "risk_assessment": self._get_risk_assessment(daily_works, order),
                "optimization_suggestions": self._get_optimization_suggestions(daily_works)
            }

            # 5. Bo'limlar va guruhlar tahlili
            print(55555555555555555)
            organizational_analysis = {
                "department_performance": self._get_department_performance(daily_works),
                "group_performance": self._get_group_performance(daily_works),
                "cross_department_comparison": self._get_cross_department_comparison(daily_works)
            }

            response = {
                "order_info": order_info,
                "production_analysis": production_analysis,
                "workforce_analysis": workforce_analysis,
                "tarification_analysis": tarification_analysis,
                "predictive_analysis": predictive_analysis,
                "organizational_analysis": organizational_analysis
            }
            print(response)
            serializer = OrderAnalyticsSerializer(response)
            return ApiResponse.success(serializer.data)

        except Orders.DoesNotExist:
            return ApiResponse.error(
                "Order not found",
                status=status.HTTP_404_NOT_FOUND
            )
        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_optimization_suggestions(self, daily_works):
        if daily_works:
            """Optimizatsiya tavsiyalari"""
            # Worker performance analysis
            worker_performance = self._get_worker_performance(daily_works)

            # Resource utilization
            resource_util = self._get_resource_utilization(daily_works)

            # Efficiency analysis
            efficiency_metrics = self._get_efficiency_metrics(daily_works)

            suggestions = []

            # Worker related suggestions
            if worker_performance.filter(efficiency_score__lt=70).exists():
                suggestions.append({
                    'type': 'training_needed',
                    'priority': 'high',
                    'description': 'Some workers showing low efficiency scores',
                    'affected_workers': list(worker_performance.filter(
                        efficiency_score__lt=70
                    ).values('employee_id', 'employee__name', 'efficiency_score'))
                })

            # Resource utilization suggestions
            if resource_util['worker_utilization']['avg_worker_utilization'] < 70:
                suggestions.append({
                    'type': 'resource_optimization',
                    'priority': 'medium',
                    'description': 'Worker utilization is below optimal levels',
                    'details': resource_util['worker_utilization']
                })

            # Efficiency improvement suggestions
            if efficiency_metrics['avg_productivity'] < 0.8:
                suggestions.append({
                    'type': 'process_improvement',
                    'priority': 'high',
                    'description': 'Overall productivity is below target',
                    'metrics': efficiency_metrics
                })

            return {
                'suggestions': suggestions,
                'implementation_priority': self._get_implementation_priority(suggestions),
                'expected_impact': self._calculate_optimization_impact(suggestions)
            }
        else:
            {}

    def _get_implementation_priority(self, suggestions):
        """Amalga oshirish ustuvorligini aniqlash"""
        priority_scores = {
            'high': 3,
            'medium': 2,
            'low': 1
        }

        return [
            {
                'suggestion': suggestion,
                'priority_score': priority_scores[suggestion['priority']],
                'implementation_order': index + 1
            }
            for index, suggestion in enumerate(sorted(
                suggestions,
                key=lambda x: priority_scores[x['priority']],
                reverse=True
            ))
        ]

    def _calculate_optimization_impact(self, suggestions):
        """Optimizatsiya ta'sirini hisoblash"""
        impact_scores = {
            'training_needed': 0.15,
            'resource_optimization': 0.10,
            'process_improvement': 0.20
        }

        total_impact = sum(
            impact_scores[suggestion['type']]
            for suggestion in suggestions
        )

        return {
            'productivity_improvement': f"{total_impact * 100:.1f}%",
            'cost_reduction': f"{total_impact * 0.8 * 100:.1f}%",
            'quality_improvement': f"{total_impact * 0.6 * 100:.1f}%"
        }

    def _get_risk_assessment(self, daily_works, order):
        """Risk tahlili"""
        try:
            print("Starting risk assessment...")

            # Production volatility
            volatility = daily_works.values('date').annotate(
                daily_production=ExpressionWrapper(
                    Coalesce(Sum('quantity'), Value(0)),
                    output_field=FloatField()
                )
            ).aggregate(
                std_dev=ExpressionWrapper(
                    Coalesce(StdDev('daily_production'), Value(0)),
                    output_field=FloatField()
                ),
                avg_prod=ExpressionWrapper(
                    Coalesce(Avg('daily_production'), Value(0)),
                    output_field=FloatField()
                )
            )

            coefficient_of_variation = 0
            if volatility['avg_prod']:
                coefficient_of_variation = float(volatility['std_dev']) / float(volatility['avg_prod'])

            # Worker dependency risk
            worker_stats = daily_works.values(
                'employee_id',
                'employee__name'
            ).annotate(
                total_production=ExpressionWrapper(
                    Coalesce(Sum('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                unique_operations=Count('tarification_id', distinct=True)
            )

            # Calculate average production
            avg_production = worker_stats.aggregate(
                avg_prod=ExpressionWrapper(
                    Coalesce(Avg('total_production'), Value(0)),
                    output_field=FloatField()
                )
            )['avg_prod']

            # Count key workers and specialists
            key_workers = sum(1 for w in worker_stats if w['total_production'] >= (avg_production * 2))
            specialist_workers = sum(1 for w in worker_stats if w['unique_operations'] == 1)

            worker_risk = {
                'key_workers': key_workers,
                'specialist_workers': specialist_workers
            }

            # Resource risks
            daily_resources = daily_works.values('date').annotate(
                worker_count=ExpressionWrapper(
                    Count('employee', distinct=True),
                    output_field=FloatField()
                ),
                max_workers=ExpressionWrapper(
                    Coalesce(Max('employee_id'), Value(1)),
                    output_field=FloatField()
                )
            ).annotate(
                resource_utilization=Case(
                    When(
                        max_workers__gt=0,
                        then=ExpressionWrapper(
                            F('worker_count') * 100.0 / F('max_workers'),
                            output_field=FloatField()
                        )
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                )
            ).annotate(
                efficiency_drop=Case(
                    When(
                        resource_utilization__lt=70,
                        then=Value(True)
                    ),
                    default=Value(False),
                    output_field=BooleanField()
                )
            )

            resource_risk = daily_resources.aggregate(
                high_utilization_days=Count(
                    'date',
                    filter=Q(resource_utilization__gt=90)
                ),
                low_utilization_days=Count(
                    'date',
                    filter=Q(resource_utilization__lt=70)
                ),
                efficiency_drop_days=Count(
                    'date',
                    filter=Q(efficiency_drop=True)
                )
            )

            # Deadline risk
            completion_forecast = self._get_completion_forecast(order, daily_works)
            estimated_days = float(completion_forecast['estimated_days'])
            deadline_risk = 'High' if estimated_days > 30 else 'Medium' if estimated_days > 15 else 'Low'

            response = {
                'production_risk': {
                    'coefficient_of_variation': round(coefficient_of_variation, 2),
                    'risk_level': 'High' if coefficient_of_variation > 0.5 else
                    'Medium' if coefficient_of_variation > 0.2 else 'Low',
                    'volatility_metrics': {
                        'std_dev': round(float(volatility['std_dev']), 2),
                        'avg_prod': round(float(volatility['avg_prod']), 2)
                    }
                },
                'worker_risk': {
                    'key_worker_dependency': worker_risk['key_workers'],
                    'specialist_dependency': worker_risk['specialist_workers'],
                    'risk_level': 'High' if worker_risk['key_workers'] > 3 else
                    'Medium' if worker_risk['key_workers'] > 1 else 'Low'
                },
                'deadline_risk': {
                    'level': deadline_risk,
                    'factors': self._identify_deadline_risk_factors(daily_works)
                },
                'resource_risk': {
                    'metrics': {
                        'high_utilization_days': resource_risk['high_utilization_days'],
                        'low_utilization_days': resource_risk['low_utilization_days'],
                        'efficiency_drop_days': resource_risk['efficiency_drop_days']
                    },
                    'risk_level': 'High' if resource_risk['high_utilization_days'] > 10 else
                    'Medium' if resource_risk['high_utilization_days'] > 5 else 'Low'
                }
            }
            print("Risk assessment completed successfully")
            return response

        except Exception as e:
            print(f"Risk assessment error: {str(e)}")
            raise ApiResponse.error(str(e))

    def _identify_deadline_risk_factors(self, daily_works):
        """Deadline risk faktorlarini aniqlash"""
        factors = []

        # Productivity trend
        recent_productivity = daily_works.filter(
            date__gte=timezone.now().date() - timedelta(days=7)
        ).aggregate(
            avg_prod=Avg('quantity')
        )['avg_prod'] or 0

        historical_productivity = daily_works.aggregate(
            avg_prod=Avg('quantity')
        )['avg_prod'] or 0

        if recent_productivity < historical_productivity * 0.8:
            factors.append({
                'type': 'productivity_decline',
                'severity': 'high',
                'description': 'Recent productivity is significantly lower than historical average'
            })

        # Worker availability
        attendance_issues = daily_works.values('date').annotate(
            attendance_rate=ExpressionWrapper(
                Count('employee', filter=Q(employee__attendances__status='PRESENT')) * 100.0 /
                Count('employee'),
                output_field=FloatField()
            )
        ).filter(attendance_rate__lt=80).count()

        if attendance_issues > 3:
            factors.append({
                'type': 'attendance_issues',
                'severity': 'medium',
                'description': 'Frequent low attendance rates observed'
            })

        return factors

    def _get_completion_forecast(self, order, daily_works):
        """Tugash muddati prognozi"""
        try:
            # Base statistics with explicit FloatField output
            daily_stats = daily_works.values('date').annotate(
                daily_production=ExpressionWrapper(
                    Coalesce(Sum('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                worker_count=ExpressionWrapper(
                    Count('employee', distinct=True),
                    output_field=FloatField()
                )
            ).order_by('date')

            # Main aggregated stats with explicit FloatField output
            avg_stats = daily_works.aggregate(
                avg_daily_production=ExpressionWrapper(
                    Coalesce(Avg('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                std_dev_production=ExpressionWrapper(
                    Coalesce(StdDev('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                total_done=ExpressionWrapper(
                    Coalesce(Sum('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                total_workers=ExpressionWrapper(
                    Count('employee', distinct=True),
                    output_field=FloatField()
                )
            )

            # Calculate remaining work
            remaining_quantity = order.quantity - float(avg_stats['total_done'])

            # Calculate average efficiency
            avg_efficiency = 0.0
            total_workers = float(avg_stats['total_workers'])
            if total_workers > 0:
                avg_efficiency = (float(avg_stats['avg_daily_production']) * 100.0) / total_workers

            # Base estimation
            estimated_days = 0.0
            avg_daily_prod = float(avg_stats['avg_daily_production'])
            if avg_daily_prod > 0:
                estimated_days = remaining_quantity / avg_daily_prod

            # Get efficiency trend for last 7 days
            efficiency_trend = []
            eff_data = daily_works.values('date').annotate(
                production=ExpressionWrapper(
                    Coalesce(Sum('quantity'), Value(0)),
                    output_field=FloatField()
                ),
                worker_count=ExpressionWrapper(
                    Count('employee', distinct=True),
                    output_field=FloatField()
                )
            ).order_by('-date')[:7]

            for day in eff_data:
                efficiency = 0.0
                worker_count = float(day['worker_count'])
                if worker_count > 0:
                    efficiency = (float(day['production']) * 100.0) / worker_count

                efficiency_trend.append({
                    'date': day['date'],
                    'efficiency': round(efficiency, 2),
                    'production': float(day['production']),
                    'workers': float(day['worker_count'])
                })

            # Calculate recent efficiency
            if efficiency_trend:
                efficiency_values = [item['efficiency'] for item in efficiency_trend]
                recent_efficiency = sum(efficiency_values) / len(efficiency_values)

                if avg_efficiency > 0:
                    efficiency_factor = recent_efficiency / avg_efficiency
                    if efficiency_factor > 0:
                        estimated_days = estimated_days / efficiency_factor

            # Calculate completion date
            estimated_completion_date = timezone.now().date() + timedelta(days=int(estimated_days))

            response_data = {
                'remaining_quantity': float(remaining_quantity),
                'estimated_days': round(float(estimated_days), 2),
                'estimated_completion_date': estimated_completion_date,
                'on_schedule': estimated_completion_date <= order.end_date.date(),
                'historical_performance': {
                    'avg_daily_production': round(float(avg_stats['avg_daily_production']), 2),
                    'std_dev_production': round(float(avg_stats['std_dev_production']), 2),
                    'avg_workers': round(float(avg_stats['total_workers']), 2),
                    'avg_efficiency': round(float(avg_efficiency), 2)
                },
                'confidence_metrics': {
                    'variance': round(float(avg_stats['std_dev_production']) ** 2, 2),
                    'efficiency_trend': efficiency_trend,
                    'prediction_accuracy': self._calculate_prediction_accuracy(list(daily_stats), avg_stats)
                }
            }

            return response_data

        except Exception as e:
            print(f"Error in completion forecast: {str(e)}")
            raise e

    def _calculate_prediction_accuracy(self, daily_stats, avg_stats):
        """Bashorat aniqligini hisoblash"""
        try:
            if not daily_stats:
                return 0.0

            actual_values = [day['daily_production'] for day in daily_stats]
            predicted_value = avg_stats['avg_daily_production']

            mape_sum = 0.0
            valid_count = 0

            for actual in actual_values:
                if actual != 0:
                    mape_sum += abs((actual - predicted_value) / actual) * 100
                    valid_count += 1

            if valid_count > 0:
                mape = mape_sum / valid_count
                return round(100.0 - mape, 2)

            return 0.0

        except Exception as e:
            print(f"Error in prediction accuracy: {str(e)}")
            return 0.0

    def _get_attendance_impact(self, daily_works):
        """Davomat ta'siri"""
        attendance_impact = daily_works.values('date').annotate(
            total_workers=Count('employee', distinct=True),
            present_workers=Count(
                'employee',
                filter=Q(employee__attendances__status='PRESENT'),
                distinct=True
            ),
            absent_workers=Count(
                'employee',
                filter=Q(employee__attendances__status='ABSENT'),
                distinct=True
            ),
            production=Sum('quantity'),
            expected_production=ExpressionWrapper(
                Cast(F('total_workers'), FloatField()) * Cast(Avg('quantity'), FloatField()),
                output_field=FloatField()
            ),
            attendance_impact=Case(
                When(
                    expected_production__gt=0,
                    then=ExpressionWrapper(
                        (Cast(F('production'), FloatField()) - Cast(F('expected_production'), FloatField())) * 100.0
                        / Cast(F('expected_production'), FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            ),
            productivity_per_worker=Case(
                When(
                    present_workers__gt=0,
                    then=ExpressionWrapper(
                        Cast(F('production'), FloatField()) / Cast(F('present_workers'), FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            )
        ).order_by('date')

        # Attendance vs Productivity Correlation
        attendance_correlation = daily_works.values('date').annotate(
            total_emp=Count('employee', distinct=True),
            present_emp=Count(
                'employee',
                filter=Q(employee__attendances__status='PRESENT'),
                distinct=True
            ),
            attendance_rate=Case(
                When(
                    total_emp__gt=0,
                    then=ExpressionWrapper(
                        Cast('present_emp', FloatField()) * 100.0 / Cast('total_emp', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            ),
            productivity_rate=Case(
                When(
                    total_emp__gt=0,
                    then=ExpressionWrapper(
                        Cast(Sum('quantity'), FloatField()) * 100.0 / Cast('total_emp', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            ),
            overtime_hours=ExpressionWrapper(
                Coalesce(Sum(Cast('employee__attendances__overtime_hours', FloatField())), Value(0.0)),
                output_field=FloatField()
            ),
            work_hours=ExpressionWrapper(
                Coalesce(Sum(Cast('employee__attendances__work_hours', FloatField())), Value(0.0)),
                output_field=FloatField()
            )
        ).order_by('date')

        # Impact by Department
        department_impact = daily_works.values(
            'employee__department__name'
        ).annotate(
            total_emp=Count('employee', distinct=True),
            present_emp=Count(
                'employee',
                filter=Q(employee__attendances__status='PRESENT'),
                distinct=True
            )
        ).annotate(
            avg_attendance=Case(
                When(
                    total_emp__gt=0,
                    then=ExpressionWrapper(
                        Cast('present_emp', FloatField()) * 100.0 / Cast('total_emp', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            ),
            avg_productivity=Case(
                When(
                    total_emp__gt=0,
                    then=ExpressionWrapper(
                        Cast(Avg('quantity'), FloatField()) * 100.0 / Cast('total_emp', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            )
        ).annotate(
            impact_score=Case(
                When(
                    avg_attendance__gt=0,
                    then=ExpressionWrapper(
                        (Cast(F('avg_productivity'), FloatField()) - Cast(F('avg_attendance'), FloatField())) * 100.0
                        / Cast(F('avg_attendance'), FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            )
        ).order_by('-impact_score')

        return {
            'daily_impact': list(attendance_impact),
            'attendance_correlation': list(attendance_correlation),
            'department_impact': list(department_impact)
        }

    def _calculate_daily_target(self, order, total_stats):
        """Kunlik maqsadni hisoblash"""
        remaining_days = (order.end_date.date() - timezone.now().date()).days
        if remaining_days <= 0:
            return 0

        remaining_quantity = order.quantity - (total_stats['total_completed'] or 0)
        # Cast the division to FloatField to ensure consistent type
        return ExpressionWrapper(
            Value(remaining_quantity) / Value(remaining_days) if remaining_days > 0 else 0,
            output_field=FloatField()
        )

    def _get_overall_stats(self, order, daily_works):
        """Umumiy statistika"""
        total_stats = daily_works.aggregate(
            total_completed=ExpressionWrapper(
                Coalesce(Sum('quantity'), Value(0)),
                output_field=FloatField()
            ),
            total_workers=ExpressionWrapper(
                Count('employee', distinct=True),
                output_field=FloatField()
            ),
            total_amount=ExpressionWrapper(
                Coalesce(Sum(F('quantity') * F('tarification__summa')), Value(0)),
                output_field=FloatField()
            ),
            avg_daily_production=ExpressionWrapper(
                Coalesce(Avg('quantity'), Value(0)),
                output_field=FloatField()
            ),
            total_work_days=ExpressionWrapper(
                Count('date', distinct=True),
                output_field=FloatField()
            ),
            max_daily_production=ExpressionWrapper(
                Coalesce(Max('quantity'), Value(0)),
                output_field=FloatField()
            ),
            min_daily_production=ExpressionWrapper(
                Coalesce(Min('quantity'), Value(0)),
                output_field=FloatField()
            )
        )

        # Python calculations for derived values
        total_completed = float(total_stats['total_completed'])
        order_quantity = float(order.quantity)

        completion_rate = 0.0
        if order_quantity > 0:
            completion_rate = (total_completed * 100.0) / order_quantity

        remaining_quantity = order_quantity - total_completed

        remaining_days = (order.end_date.date() - timezone.now().date()).days
        daily_target = 0.0
        if remaining_days > 0:
            daily_target = remaining_quantity / remaining_days

        # Constructing the response with native Python types
        response = {
            'total_stats': {
                'total_completed': total_completed,
                'total_workers': float(total_stats['total_workers']),
                'total_amount': float(total_stats['total_amount']),
                'avg_daily_production': float(total_stats['avg_daily_production']),
                'total_work_days': float(total_stats['total_work_days']),
                'max_daily_production': float(total_stats['max_daily_production']),
                'min_daily_production': float(total_stats['min_daily_production'])
            },
            'completion_stats': {
                'total_plan': order_quantity,
                'total_completed': total_completed,
                'completion_rate': completion_rate,
                'remaining_quantity': remaining_quantity,
                'daily_target': daily_target,
                'production_variance': {
                    'max': float(total_stats['max_daily_production']),
                    'min': float(total_stats['min_daily_production']),
                    'avg': float(total_stats['avg_daily_production'])
                }
            }
        }

        return response

    def _get_production_trends(self, daily_works, group_by):
        """Ishlab chiqarish trends"""
        date_trunc = {
            'daily': TruncDate('date'),
            'weekly': TruncWeek('date'),
            'monthly': TruncMonth('date')
        }[group_by]

        # Base aggregation
        base_trends = daily_works.annotate(
            period=date_trunc
        ).values('period').annotate(
            production=Sum('quantity'),
            workers=Count('employee', distinct=True),
            efficiency=ExpressionWrapper(
                Sum('quantity') * 100.0 / Cast(Count('employee', distinct=True), FloatField()),
                output_field=FloatField()
            )
        ).order_by('period')
        # Convert to list to process in Python
        trends_list = list(base_trends)
        # Calculate moving average, growth rate and efficiency metrics
        for i, trend in enumerate(trends_list):
            # 7-day moving average
            start_idx = max(0, i - 6)  # Get up to 7 previous days
            period_slice = trends_list[start_idx:i + 1]
            if period_slice:
                production_values = [p['production'] for p in period_slice]
                trend['ma_7day'] = sum(production_values) / len(production_values)
            else:
                trend['ma_7day'] = trend['production']

            # Growth rate
            if i > 0:
                prev_production = trends_list[i - 1]['production']
                if prev_production > 0:
                    trend['growth_rate'] = ((trend['production'] - prev_production) * 100.0 / prev_production)
                else:
                    trend['growth_rate'] = 0.0
            else:
                trend['growth_rate'] = 0.0

            # Average worker production
            trend['avg_worker_production'] = (
                trend['production'] / trend['workers'] if trend['workers'] > 0 else 0.0
            )
            # Clean up and format numbers
            trend['efficiency'] = round(trend['efficiency'], 2)
            trend['ma_7day'] = round(trend['ma_7day'], 2)
            trend['growth_rate'] = round(trend['growth_rate'], 2)
            trend['avg_worker_production'] = round(trend['avg_worker_production'], 2)
        return trends_list

    def _get_efficiency_metrics(self, daily_works):
        """Samaradorlik ko'rsatkichlari"""
        metrics = daily_works.annotate(
            productivity_rate=ExpressionWrapper(
                F('quantity') * 1.0 / F('tarification__second'),
                output_field=FloatField()
            ),
            labor_efficiency=ExpressionWrapper(
                F('quantity') * 1.0 / Cast(Count('employee', distinct=True), FloatField()),
                output_field=FloatField()
            ),
            cost_efficiency=ExpressionWrapper(
                Case(
                    When(
                        quantity__gt=0,
                        tarification__summa__gt=0,
                        then=F('quantity') * 1.0 / (F('quantity') * F('tarification__summa'))
                    ),
                    default=Value(0),
                    output_field=FloatField()
                ),
                output_field=FloatField()
            )
        ).aggregate(
            avg_productivity=Coalesce(Avg('productivity_rate'), 0.0),
            avg_labor_efficiency=Coalesce(Avg('labor_efficiency'), 0.0),
            avg_cost_efficiency=Coalesce(Avg('cost_efficiency'), 0.0)
        )

        # Umumiy samaradorlik balli
        metrics['total_efficiency_score'] = (
                                                    metrics['avg_productivity'] +
                                                    metrics['avg_labor_efficiency'] +
                                                    metrics['avg_cost_efficiency']
                                            ) / 3.0

        # Kunlik samaradorlik trendi
        daily_efficiency = daily_works.values('date').annotate(
            daily_efficiency=ExpressionWrapper(
                Sum('quantity') * 100.0 / Cast(Count('employee', distinct=True), FloatField()),
                output_field=FloatField()
            ),
            daily_productivity=ExpressionWrapper(
                Avg('quantity') * 1.0 / Avg('tarification__second'),
                output_field=FloatField()
            ),
            worker_count=Count('employee', distinct=True)
        ).order_by('date')

        metrics['daily_efficiency_trend'] = list(daily_efficiency)
        return metrics

    def _get_quality_metrics(self, daily_works):

        """Sifat ko'rsatkichlari"""
        if daily_works:
            return daily_works.aggregate(
                total_production=Sum('quantity'),
                defect_rate=ExpressionWrapper(
                    Count('id', filter=Q(quantity__lt=0)) * 100.0 / Count('id'),
                    output_field=FloatField()
                ),
                rework_rate=ExpressionWrapper(
                    Count('id', filter=Q(is_own_task=False)) * 100.0 / Count('id'),
                    output_field=FloatField()
                ),
                first_pass_yield=ExpressionWrapper(
                    (Count('id') - Count('id', filter=Q(quantity__lt=0) | Q(is_own_task=False)))
                    * 100.0 / Count('id'),
                    output_field=FloatField()
                )
            )
        else:
            return {}

    def _get_resource_utilization(self, daily_works):
        """Resurslardan foydalanish"""
        # Workers utilization
        worker_util = daily_works.values('employee').annotate(
            total_hours=Sum('tarification__second') / 3600,
            total_production=Sum('quantity'),
            utilization_rate=ExpressionWrapper(
                Sum('tarification__second') * 100.0 / (8 * 3600 * Count('date', distinct=True)),
                output_field=FloatField()
            )
        ).aggregate(
            avg_worker_utilization=Avg('utilization_rate'),
            max_worker_utilization=Max('utilization_rate'),
            min_worker_utilization=Min('utilization_rate')
        )

        # Time utilization
        time_util = daily_works.annotate(
            hour=ExtractHour('created_at')
        ).values('hour').annotate(
            production=Sum('quantity'),
            workers=Count('employee', distinct=True)
        ).order_by('hour')

        return {
            'worker_utilization': worker_util,
            'time_distribution': list(time_util)
        }

    def _get_worker_performance(self, daily_works):
        """Ishchilar samaradorligi"""
        return daily_works.values(
            'employee_id',
            'employee__name',
            'employee__department__name'
        ).annotate(
            total_production=Sum('quantity'),
            work_days=Count('date', distinct=True),
            avg_daily_production=Avg('quantity'),
            efficiency_score=ExpressionWrapper(
                Sum('quantity') * 100.0 / Count('date', distinct=True),
                output_field=FloatField()
            ),
            performance_percentile=Window(
                expression=PercentRank(),
                order_by=F('efficiency_score').desc()
            ),
            consistency_score=StdDev('quantity'),
            skill_level=Case(
                When(efficiency_score__gte=90, then=Value('High')),
                When(efficiency_score__gte=70, then=Value('Medium')),
                default=Value('Low'),
                output_field=models.CharField(max_length=10)
            ),
            attendance_rate=ExpressionWrapper(
                Count('date', filter=Q(employee__attendances__status='PRESENT')) * 100.0
                / Count('date', distinct=True),
                output_field=FloatField()
            )
        ).order_by('-efficiency_score')

    def _get_team_productivity(self, daily_works):
        """Jamoa unumdorligi"""
        team_stats = daily_works.values('date').annotate(
            total_production=Sum('quantity'),
            total_workers=Count('employee', distinct=True),
            team_efficiency=ExpressionWrapper(
                Case(
                    When(
                        total_workers__gt=0,
                        then=Cast('total_production', FloatField()) * 100.0 / Cast('total_workers', FloatField())
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                output_field=FloatField()
            ),
            avg_production_per_worker=ExpressionWrapper(
                Case(
                    When(
                        total_workers__gt=0,
                        then=Cast('total_production', FloatField()) / Cast('total_workers', FloatField())
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                output_field=FloatField()
            )
        ).order_by('date')

        # Team collaboration metrics
        collaboration = daily_works.values('date').annotate(
            total_tasks=Count('id'),
            cross_department_work=Count(
                'id',
                filter=~Q(employee__department_id=F('tarification__user__department_id'))
            ),
            team_size=Count('employee', distinct=True),
            non_own_tasks=Count('id', filter=Q(is_own_task=False))
        ).annotate(
            collaboration_rate=ExpressionWrapper(
                Case(
                    When(
                        total_tasks__gt=0,
                        then=Cast('non_own_tasks', FloatField()) * 100.0 / Cast('total_tasks', FloatField())
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                output_field=FloatField()
            )
        ).order_by('date')

        return {
            'team_stats': list(team_stats),
            'collaboration_metrics': list(collaboration)
        }

    def _get_skill_distribution(self, daily_works):
        """Malaka taqsimoti"""
        skill_stats = daily_works.values(
            'employee_id',
            'employee__name'
        ).annotate(
            total_production=Sum('quantity'),
            unique_operations=Count('tarification_id', distinct=True),
            avg_efficiency=ExpressionWrapper(
                Sum('quantity') * 100.0 / Count('date', distinct=True),
                output_field=FloatField()
            ),
            skill_score=ExpressionWrapper(
                (Sum('quantity') * Count('tarification_id', distinct=True))
                / Count('date', distinct=True),
                output_field=FloatField()
            )
        ).order_by('-skill_score')

        # Malaka guruhlari
        skill_groups = {
            'expert': skill_stats.filter(skill_score__gte=90).count(),
            'advanced': skill_stats.filter(skill_score__gte=70, skill_score__lt=90).count(),
            'intermediate': skill_stats.filter(skill_score__gte=50, skill_score__lt=70).count(),
            'beginner': skill_stats.filter(skill_score__lt=50).count()
        }

        # Operation coverage
        operation_coverage = daily_works.values(
            'tarification_id',
            'tarification__name'
        ).annotate(
            workers=Count('employee_id', distinct=True),
            avg_efficiency=Avg('quantity'),
            skill_requirement=Case(
                When(avg_efficiency__gte=90, then=Value('High')),
                When(avg_efficiency__gte=70, then=Value('Medium')),
                default=Value('Low')
            )
        ).order_by('-avg_efficiency')

        return {
            'worker_skills': list(skill_stats),
            'skill_groups': skill_groups,
            'operation_coverage': list(operation_coverage)
        }

    def _get_workload_analysis(self, daily_works):
        """Ish yuklamasi tahlili"""
        workload = daily_works.values(
            'employee_id',
            'employee__name',
            'date'
        ).annotate(
            daily_operations=Count('tarification_id'),
            total_work_seconds=Sum('tarification__second'),
            workload_percent=ExpressionWrapper(
                Sum('tarification__second') * 100.0 / (8 * 3600),  # 8 soatlik ish kuni
                output_field=FloatField()
            ),
            overload_status=Case(
                When(workload_percent__gt=100, then=Value('Overloaded')),
                When(workload_percent__gte=80, then=Value('Optimal')),
                default=Value('Underutilized')
            )
        ).order_by('date', 'employee_id')

        # Workload distribution
        distribution = workload.aggregate(
            avg_workload=Avg('workload_percent'),
            max_workload=Max('workload_percent'),
            min_workload=Min('workload_percent'),
            overloaded_days=Count('id', filter=Q(workload_percent__gt=100)),
            optimal_days=Count('id', filter=Q(workload_percent__gte=80, workload_percent__lte=100)),
            underutilized_days=Count('id', filter=Q(workload_percent__lt=80))
        )

        return {
            'daily_workload': list(workload),
            'workload_distribution': distribution
        }

    def _get_tarification_performance(self, daily_works):
        """Tarifikatsiya samaradorligi"""
        performance = daily_works.values(
            'tarification_id',
            'tarification__name',
            'tarification__code'
        ).annotate(
            total_quantity=Sum('quantity'),
            total_workers=Count('employee_id', distinct=True),
            avg_production=Avg('quantity'),
            efficiency_rate=ExpressionWrapper(
                Sum('quantity') * 100.0 / Count('employee_id', distinct=True),
                output_field=FloatField()
            ),
            total_cost=Sum(F('quantity') * F('tarification__summa')),
            cost_per_unit=ExpressionWrapper(
                F('total_cost') / F('total_quantity'),
                output_field=FloatField()
            )
        ).order_by('-efficiency_rate')

        # Performance trends
        trends = daily_works.values(
            'date',
            'tarification_id'
        ).annotate(
            daily_production=Sum('quantity'),
            daily_workers=Count('employee_id', distinct=True),
            daily_efficiency=ExpressionWrapper(
                Sum('quantity') * 100.0 / Count('employee_id', distinct=True),
                output_field=FloatField()
            )
        ).order_by('date', 'tarification_id')

        return {
            'tarification_stats': list(performance),
            'daily_performance': list(trends)
        }

    def _get_cost_analysis(self, daily_works):
        """Xarajatlar tahlili"""
        # Basic cost metrics
        cost_metrics = daily_works.aggregate(
            total_cost=Sum(F('quantity') * F('tarification__summa')),
            total_production=Sum('quantity'),
            avg_cost_per_unit=ExpressionWrapper(
                Sum(F('quantity') * F('tarification__summa')) / Sum('quantity'),
                output_field=FloatField()
            )
        )

        # Cost breakdown by tarification
        cost_breakdown = daily_works.values(
            'tarification_id',
            'tarification__name'
        ).annotate(
            total_cost=Sum(F('quantity') * F('tarification__summa')),
            units_produced=Sum('quantity'),
            cost_per_unit=ExpressionWrapper(
                F('total_cost') / F('units_produced'),
                output_field=FloatField()
            ),
            cost_percentage=ExpressionWrapper(
                F('total_cost') * 100.0 / Sum(F('quantity') * F('tarification__summa')),
                output_field=FloatField()
            )
        ).order_by('-total_cost')

        # Daily cost trends
        daily_costs = daily_works.values('date').annotate(
            daily_cost=Sum(F('quantity') * F('tarification__summa')),
            units_produced=Sum('quantity'),
            daily_cost_per_unit=ExpressionWrapper(
                F('daily_cost') / F('units_produced'),
                output_field=FloatField()
            )
        ).order_by('date')

        return {
            'cost_metrics': cost_metrics,
            'cost_breakdown': list(cost_breakdown),
            'daily_costs': list(daily_costs)
        }

    def _get_complexity_metrics(self, daily_works):
        """Murakkablik ko'rsatkichlari"""
        # Operation complexity
        complexity = daily_works.values(
            'tarification_id',
            'tarification__name'
        ).annotate(
            total_records=Count('id'),
            error_count=Count('id', filter=Q(quantity__lt=0)),
            avg_time_per_unit=Cast(Avg('tarification__second'), FloatField()),
            avg_production=Cast(Avg('quantity'), FloatField()),
            max_production=Cast(Max('quantity'), FloatField())
        ).annotate(
            error_rate=Case(
                When(
                    total_records__gt=0,
                    then=ExpressionWrapper(
                        Cast('error_count', FloatField()) * 100.0 / Cast('total_records', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            ),
            worker_proficiency=Case(
                When(
                    max_production__gt=0,
                    then=ExpressionWrapper(
                        Cast('avg_production', FloatField()) * 100.0 / Cast('max_production', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            )
        ).annotate(
            complexity_score=Case(
                When(
                    worker_proficiency__gt=0,
                    then=ExpressionWrapper(
                        (Cast('avg_time_per_unit', FloatField()) * Cast('error_rate', FloatField()))
                        / Cast('worker_proficiency', FloatField()),
                        output_field=FloatField()
                    )
                ),
                default=Value(0.0),
                output_field=FloatField()
            )
        ).order_by('-complexity_score')

        # Worker adaptation
        adaptation_data = daily_works.values(
            'employee_id',
            'employee__name',
            'tarification_id'
        ).annotate(
            first_date=Min('date'),
            last_date=Max('date')
        )

        adaptation_list = []
        for data in adaptation_data:
            first_prod = daily_works.filter(
                employee_id=data['employee_id'],
                tarification_id=data['tarification_id'],
                date=data['first_date']
            ).aggregate(
                prod=Coalesce(Avg('quantity'), 0.0)
            )['prod']

            last_prod = daily_works.filter(
                employee_id=data['employee_id'],
                tarification_id=data['tarification_id'],
                date=data['last_date']
            ).aggregate(
                prod=Coalesce(Avg('quantity'), 0.0)
            )['prod']

            # Calculate improvement rate
            improvement_rate = (
                ((last_prod - first_prod) * 100.0 / first_prod)
                if first_prod > 0 else 0.0
            )

            adaptation_list.append({
                'employee_id': data['employee_id'],
                'employee_name': data['employee__name'],
                'tarification_id': data['tarification_id'],
                'first_day_production': first_prod,
                'last_day_production': last_prod,
                'improvement_rate': round(improvement_rate, 2)
            })

        # Sort by improvement rate
        adaptation_list.sort(key=lambda x: x['improvement_rate'], reverse=True)

        return {
            'operation_complexity': list(complexity),
            'worker_adaptation': adaptation_list
        }

    def _get_efficiency_by_tarification(self, daily_works):
        """Tarifikatsiya bo'yicha samaradorlik"""
        efficiency = daily_works.values(
            'tarification_id',
            'tarification__name'
        ).annotate(
            total_quantity=Sum('quantity'),
            total_time=Sum('tarification__second'),
            total_workers=Count('employee_id', distinct=True),
            efficiency_rate=ExpressionWrapper(
                Sum('quantity') * 100.0 / (Sum('tarification__second') / 3600),
                output_field=FloatField()
            ),
            productivity_index=ExpressionWrapper(
                (Sum('quantity') / Count('employee_id', distinct=True))
                / (Sum('tarification__second') / 3600),
                output_field=FloatField()
            )
        ).order_by('-efficiency_rate')

        # Time-based efficiency
        time_efficiency = daily_works.values(
            'date',
            'tarification_id'
        ).annotate(
            daily_quantity=Sum('quantity'),
            daily_time=Sum('tarification__second'),
            daily_efficiency=ExpressionWrapper(
                Sum('quantity') * 100.0 / (Sum('tarification__second') / 3600),
                output_field=FloatField()
            )
        ).order_by('date', 'tarification_id')

        return {
            'tarification_efficiency': list(efficiency),
            'time_based_efficiency': list(time_efficiency)
        }

    def _get_department_performance(self, daily_works):
        """Bo'limlar samaradorligi"""
        department_stats = daily_works.values(
            'employee__department_id',
            'employee__department__name'
        ).annotate(
            total_production=Sum('quantity'),
            total_workers=Count('employee_id', distinct=True),
            total_work_days=Count('date', distinct=True),
            avg_daily_production=ExpressionWrapper(
                Sum('quantity') / Count('date', distinct=True),
                output_field=FloatField()
            ),
            efficiency_rate=ExpressionWrapper(
                Sum('quantity') * 100.0 / (Count('employee_id', distinct=True)
                                           * Count('date', distinct=True)),
                output_field=FloatField()
            ),
            attendance_rate=ExpressionWrapper(
                Count('id', filter=Q(employee__attendances__status='PRESENT')) * 100.0
                / Count('id'),
                output_field=FloatField()
            )
        ).order_by('-efficiency_rate')

        return list(department_stats)

    def _get_group_performance(self, daily_works):
        """Guruhlar samaradorligi"""
        group_stats = daily_works.values(
            'employee__group_id',
            'employee__group__name'
        ).annotate(
            total_production=Sum('quantity'),
            total_workers=Count('employee_id', distinct=True),
            total_work_days=Count('date', distinct=True),
            avg_daily_production=ExpressionWrapper(
                Sum('quantity') / Count('date', distinct=True),
                output_field=FloatField()
            ),
            efficiency_rate=ExpressionWrapper(
                Sum('quantity') * 100.0 / (Count('employee_id', distinct=True)
                                           * Count('date', distinct=True)),
                output_field=FloatField()
            ),
            attendance_rate=ExpressionWrapper(
                Count('id', filter=Q(employee__attendances__status='PRESENT')) * 100.0
                / Count('id'),
                output_field=FloatField()
            )
        ).order_by('-efficiency_rate')

        return list(group_stats)

    def _get_cross_department_comparison(self, daily_works):
        """Bo'limlararo taqqoslash"""
        # Department level metrics
        dept_metrics = self._get_department_performance(daily_works)

        # Calculate relative performance
        if dept_metrics:
            avg_efficiency = mean([d['efficiency_rate'] for d in dept_metrics])
            avg_production = mean([d['avg_daily_production'] for d in dept_metrics])

            for dept in dept_metrics:
                dept['relative_efficiency'] = (dept[
                                                   'efficiency_rate'] / avg_efficiency - 1) * 100 if avg_efficiency else 0
                dept['relative_production'] = (dept[
                                                   'avg_daily_production'] / avg_production - 1) * 100 if avg_production else 0
        else:
            avg_efficiency = 0
            avg_production = 0

        # Collaboration metrics - using Q object for department comparison
        collaboration = daily_works.values(
            'employee__department_id',
            'employee__department__name'
        ).annotate(
            internal_work=Count(
                'id',
                filter=Q(employee__department_id=F('tarification__user__department_id'))
            ),
            external_work=Count(
                'id',
                filter=~Q(employee__department_id=F('tarification__user__department_id'))
            ),
            collaboration_rate=ExpressionWrapper(
                Case(
                    When(
                        internal_work__gt=0,
                        then=Cast('external_work', FloatField()) * 100.0 / (
                                Cast('internal_work', FloatField()) + Cast('external_work', FloatField()))
                    ),
                    default=Value(0.0),
                    output_field=FloatField()
                ),
                output_field=FloatField()
            )
        ).order_by('-collaboration_rate')

        return {
            'department_metrics': dept_metrics,
            'collaboration_metrics': list(collaboration),
            'overall_metrics': {
                'avg_efficiency': avg_efficiency,
                'avg_production': avg_production
            }
        }
