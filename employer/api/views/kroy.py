from datetime import timedelta

from django.db.models import Sum, Count, Case, When, F, ExpressionWrapper, FloatField, Avg
from django.db.models.functions import TruncDate, TruncWeek, TruncMonth, Extract
from django.utils import timezone
from rest_framework import status

from employer.api.response import ApiResponse
from employer.api.views.package import BaseApiview
from employer.models.mdoels2 import Orders, OrderCuts, SpecificationCategory, PartSpecifications


class CroyMasterView(BaseApiview):
    def get(self, request, pk=None):
        try:
            if pk:
                order = Orders.objects.get(pk=pk)

                # Get all specification categories for this order
                spec_categories = SpecificationCategory.objects.filter(
                    submodel__order_model__order=order
                ).distinct()

                # Get all cuts for this order
                cuts = OrderCuts.objects.filter(order=order)

                # Calculate total required cuts from specifications
                total_required = PartSpecifications.objects.filter(
                    specification_category__in=spec_categories
                ).aggregate(total=Sum('quantity'))['total'] or 0

                # Calculate total completed cuts (status=True means confirmed)
                total_confirmed = cuts.filter(status=True).aggregate(
                    total=Sum('quantity')
                )['total'] or 0

                # Calculate total unconfirmed cuts (status=False)
                total_unconfirmed = cuts.filter(status=False).aggregate(
                    total=Sum('quantity')
                )['total'] or 0

                # Add validation to ensure unconfirmed cuts don't exceed required cuts
                if total_unconfirmed > total_required:
                    total_unconfirmed = total_required

                # Ensure confirmed + unconfirmed doesn't exceed total required
                if (total_confirmed + total_unconfirmed) > total_required:
                    total_unconfirmed = max(0, total_required - total_confirmed)

                # Calculate remaining cuts properly
                total_remaining = max(0, total_required - total_confirmed - total_unconfirmed)

                # Calculate percentages with proper validation
                confirmed_percentage = (total_confirmed / total_required * 100) if total_required else 0
                unconfirmed_percentage = (total_unconfirmed / total_required * 100) if total_required else 0

                # Ensure percentages don't exceed 100% in total
                if confirmed_percentage + unconfirmed_percentage > 100:
                    # Adjust unconfirmed percentage if the sum exceeds 100%
                    unconfirmed_percentage = max(0, 100 - confirmed_percentage)

                remaining_percentage = max(0, 100 - confirmed_percentage - unconfirmed_percentage)

                # Get daily cutting trend for confirmed cuts
                daily_confirmed_trend = cuts.filter(status=True).annotate(
                    date=TruncDate('updated_at')  # Using updated_at as confirmation time
                ).values('date').annotate(
                    total_cuts=Sum('quantity')
                ).order_by('date')

                # Get daily cutting trend for unconfirmed cuts
                daily_unconfirmed_trend = cuts.filter(status=False).annotate(
                    date=TruncDate('created_at')  # Using created_at as initial cut time
                ).values('date').annotate(
                    total_cuts=Sum('quantity')
                ).order_by('date')

                # Calculate average confirmation time (time between created_at and updated_at for confirmed cuts)
                confirmed_cuts = cuts.filter(status=True)
                avg_confirmation_time = None
                if confirmed_cuts.exists():
                    # This is a simplified calculation - in production you might want to use a more sophisticated approach
                    total_time_diff = sum([(cut.updated_at - cut.created_at).total_seconds() for cut in confirmed_cuts])
                    avg_confirmation_time = total_time_diff / confirmed_cuts.count() if confirmed_cuts.count() > 0 else 0
                    # Convert to hours
                    avg_confirmation_time = round(avg_confirmation_time / 3600, 2) if avg_confirmation_time else 0

                # Prepare detailed category data
                categories_data = []
                for category in spec_categories:
                    specs = PartSpecifications.objects.filter(specification_category=category)
                    category_cuts = cuts.filter(specification_category=category)

                    required_quantity = specs.aggregate(total=Sum('quantity'))['total'] or 0
                    confirmed_quantity = category_cuts.filter(status=True).aggregate(
                        total=Sum('quantity')
                    )['total'] or 0
                    unconfirmed_quantity = category_cuts.filter(status=False).aggregate(
                        total=Sum('quantity')
                    )['total'] or 0

                    # Add validation for category level data
                    if unconfirmed_quantity > required_quantity:
                        unconfirmed_quantity = required_quantity

                    if (confirmed_quantity + unconfirmed_quantity) > required_quantity:
                        unconfirmed_quantity = max(0, required_quantity - confirmed_quantity)

                    remaining_quantity = max(0, required_quantity - confirmed_quantity - unconfirmed_quantity)

                    category_confirmed_percentage = (
                            confirmed_quantity / required_quantity * 100) if required_quantity else 0
                    category_unconfirmed_percentage = (
                            unconfirmed_quantity / required_quantity * 100) if required_quantity else 0

                    # Ensure percentages are valid
                    if category_confirmed_percentage + category_unconfirmed_percentage > 100:
                        category_unconfirmed_percentage = max(0, 100 - category_confirmed_percentage)

                    categories_data.append({
                        'category_id': category.id,
                        'category_name': category.name,
                        'required_quantity': required_quantity,
                        'confirmed_quantity': confirmed_quantity,
                        'unconfirmed_quantity': unconfirmed_quantity,
                        'remaining_quantity': remaining_quantity,
                        'confirmed_percentage': round(category_confirmed_percentage, 2),
                        'unconfirmed_percentage': round(category_unconfirmed_percentage, 2),
                        'specifications': [
                            {
                                'id': spec.id,
                                'code': spec.code,
                                'name': spec.name,
                                'quantity': spec.quantity,
                                'comment': spec.comment
                            } for spec in specs
                        ],
                        'cuts': [
                            {
                                'id': cut.id,
                                'quantity': cut.quantity,
                                'status': 'Tasdiqlangan' if cut.status else 'Tasdiqlanmagan',
                                'cut_at': cut.cut_at,
                                'created_at': cut.created_at,
                                'updated_at': cut.updated_at,
                                'confirmation_time': (
                                                             cut.updated_at - cut.created_at).total_seconds() / 3600 if cut.status else None,
                                'cutter_name': cut.user.name,  # Initial cutter's name
                                'confirmer_name': cut.confirmer.name if cut.status and hasattr(cut,
                                                                                               'confirmer') else None
                                # Confirmer's name if confirmed
                            } for cut in category_cuts
                        ]
                    })

                data = {
                    'id': order.id,
                    'order_name': order.name,
                    'total_required': total_required,
                    'total_confirmed': total_confirmed,
                    'total_unconfirmed': total_unconfirmed,
                    'total_remaining': total_remaining,
                    'confirmed_percentage': round(confirmed_percentage, 2),
                    'unconfirmed_percentage': round(unconfirmed_percentage, 2),
                    'remaining_percentage': round(remaining_percentage, 2),
                    'avg_confirmation_time_hours': avg_confirmation_time,
                    'daily_confirmed_trend': list(daily_confirmed_trend),
                    'daily_unconfirmed_trend': list(daily_unconfirmed_trend),
                    'categories': categories_data
                }

                return ApiResponse.success(data)

            else:
                # Get all orders for the branch
                branch = request.branch_id
                orders = Orders.objects.filter(branch_id=branch)

                orders_data = []
                for order in orders:
                    spec_categories = SpecificationCategory.objects.filter(
                        submodel__order_model__order=order
                    ).distinct()

                    total_required = PartSpecifications.objects.filter(
                        specification_category__in=spec_categories
                    ).aggregate(total=Sum('quantity'))['total'] or 0

                    # Get confirmed and unconfirmed cuts
                    total_confirmed = OrderCuts.objects.filter(
                        order=order, status=True
                    ).aggregate(total=Sum('quantity'))['total'] or 0

                    total_unconfirmed = OrderCuts.objects.filter(
                        order=order, status=False
                    ).aggregate(total=Sum('quantity'))['total'] or 0

                    # Apply the same validations as above
                    if total_unconfirmed > total_required:
                        total_unconfirmed = total_required

                    if (total_confirmed + total_unconfirmed) > total_required:
                        total_unconfirmed = max(0, total_required - total_confirmed)

                    total_remaining = max(0, total_required - total_confirmed - total_unconfirmed)

                    # Calculate percentages with proper validation
                    confirmed_percentage = (total_confirmed / total_required * 100) if total_required else 0
                    unconfirmed_percentage = (total_unconfirmed / total_required * 100) if total_required else 0

                    # Ensure percentages don't exceed 100% in total
                    if confirmed_percentage + unconfirmed_percentage > 100:
                        # Adjust unconfirmed percentage if the sum exceeds 100%
                        unconfirmed_percentage = max(0, 100 - confirmed_percentage)

                    remaining_percentage = max(0, 100 - confirmed_percentage - unconfirmed_percentage)

                    # Get latest cut date
                    latest_cut = OrderCuts.objects.filter(order=order).order_by('-cut_at').first()
                    latest_cut_date = latest_cut.cut_at if latest_cut else None

                    # Get cutting progress trend (last 7 days)
                    today = timezone.now().date()
                    seven_days_ago = today - timedelta(days=7)

                    recent_cuts = OrderCuts.objects.filter(
                        order=order,
                        cut_at__date__gte=seven_days_ago
                    ).annotate(
                        date=TruncDate('cut_at')
                    ).values('date', 'status').annotate(
                        total=Sum('quantity')
                    ).order_by('date')

                    # Format the trend data
                    trend_data = []
                    for cut in recent_cuts:
                        trend_data.append({
                            'date': cut['date'],
                            'status': 'Tasdiqlangan' if cut['status'] else 'Tasdiqlanmagan',
                            'quantity': cut['total']
                        })

                    orders_data.append({
                        'id': order.id,
                        'order_name': order.name,
                        'total_required': total_required,
                        'total_confirmed': total_confirmed,
                        'total_unconfirmed': total_unconfirmed,
                        'total_remaining': total_remaining,
                        'confirmed_percentage': round(confirmed_percentage, 2),
                        'unconfirmed_percentage': round(unconfirmed_percentage, 2),
                        'remaining_percentage': round(remaining_percentage, 2),
                        'latest_cut_date': latest_cut_date,
                        'recent_trend': trend_data
                    })

                return ApiResponse.success(orders_data)

        except Orders.DoesNotExist:
            return ApiResponse.error('Order not found', status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class CroyMasterTrendView(BaseApiview):
    def get(self, request, pk=None):
        try:
            branch = request.branch_id
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            period = request.GET.get('period', 'daily')  # daily, weekly, monthly

            # Base queryset for cuts
            cuts_query = OrderCuts.objects.filter(order__branch_id=branch)

            # Apply date filters if provided
            if start_date:
                cuts_query = cuts_query.filter(cut_at__date__gte=start_date)
            if end_date:
                cuts_query = cuts_query.filter(cut_at__date__lte=end_date)

            # Get employee performance metrics
            employee_metrics = cuts_query.values('user').annotate(
                employee_name=F('user__name'),
                total_cuts=Count('id'),
                total_quantity=Sum('quantity'),
                confirmed_cuts=Sum(Case(When(status=True, then=1), default=0)),
                confirmed_quantity=Sum(Case(When(status=True, then=F('quantity')), default=0)),
                avg_confirmation_time=ExpressionWrapper(
                    Avg(Case(
                        When(status=True,
                             then=Extract(F('updated_at') - F('created_at'), 'epoch')),
                        default=None
                    )),
                    output_field=FloatField()
                )
            )

            # Calculate efficiency metrics for each employee
            for metric in employee_metrics:
                metric['confirmation_rate'] = (
                    round((metric['confirmed_cuts'] / metric['total_cuts']) * 100, 2)
                    if metric['total_cuts'] > 0 else 0
                )
                # Convert seconds to hours
                metric['avg_confirmation_time_hours'] = (
                    round(metric['avg_confirmation_time'] / 3600, 2)
                    if metric['avg_confirmation_time'] is not None else 0
                )

            # Get trend data based on period
            if period == 'weekly':
                date_trunc = TruncWeek('cut_at')
            elif period == 'monthly':
                date_trunc = TruncMonth('cut_at')
            else:  # daily
                date_trunc = TruncDate('cut_at')

            trend_data = cuts_query.annotate(
                period_date=date_trunc
            ).values('period_date').annotate(
                total_cuts=Count('id'),
                total_quantity=Sum('quantity'),
                confirmed_cuts=Sum(Case(When(status=True, then=1), default=0)),
                confirmed_quantity=Sum(Case(When(status=True, then=F('quantity')), default=0)),
                unique_employees=Count('user', distinct=True)
            ).order_by('period_date')

            # Calculate efficiency metrics for trend data
            for period in trend_data:
                period['confirmation_rate'] = (
                    round((period['confirmed_cuts'] / period['total_cuts']) * 100, 2)
                    if period['total_cuts'] > 0 else 0
                )
                period['avg_cuts_per_employee'] = (
                    round(period['total_cuts'] / period['unique_employees'], 2)
                    if period['unique_employees'] > 0 else 0
                )

            # Handle possible None values in aggregations
            total_quantity = cuts_query.aggregate(total=Sum('quantity'))['total'] or 0
            confirmed_quantity = cuts_query.filter(status=True).aggregate(
                total=Sum('quantity')
            )['total'] or 0

            # Calculate average confirmation time with error handling
            avg_confirmation_time_hours = 0
            confirmed_cuts_query = cuts_query.filter(status=True)
            if confirmed_cuts_query.exists():
                try:
                    avg_time = confirmed_cuts_query.aggregate(
                        avg_time=Avg(F('updated_at') - F('created_at'))
                    )['avg_time']

                    if avg_time is not None:
                        avg_confirmation_time_hours = round(avg_time.total_seconds() / 3600, 2)
                except Exception:
                    # If there's any error calculating, default to 0
                    avg_confirmation_time_hours = 0

            # Get overall statistics
            total_employees = cuts_query.values('user').distinct().count()
            total_cuts = cuts_query.count()
            confirmed_cuts = cuts_query.filter(status=True).count()

            overall_stats = {
                'total_employees': total_employees,
                'total_cuts': total_cuts,
                'total_quantity': total_quantity,
                'confirmed_cuts': confirmed_cuts,
                'confirmed_quantity': confirmed_quantity,
                'avg_confirmation_time_hours': avg_confirmation_time_hours
            }

            # Calculate overall efficiency metrics
            overall_stats['confirmation_rate'] = (
                round((overall_stats['confirmed_cuts'] / overall_stats['total_cuts']) * 100, 2)
                if overall_stats['total_cuts'] > 0 else 0
            )
            overall_stats['avg_cuts_per_employee'] = (
                round(overall_stats['total_cuts'] / overall_stats['total_employees'], 2)
                if overall_stats['total_employees'] > 0 else 0
            )

            response_data = {
                'overall_stats': overall_stats,
                'employee_metrics': list(employee_metrics),
                'trend_data': list(trend_data)
            }

            return ApiResponse.success(response_data)

        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)
