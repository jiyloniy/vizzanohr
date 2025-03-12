from django.db.models import Sum, F
from django.db.models.functions import TruncDate, TruncMonth, TruncYear
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import PackageOutcome, Orders


class BaseApiview(APIView):
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]


class PackageOutcomeView(BaseApiview):

    def get(self, request, pk=None):
        try:

            if pk:
                order = Orders.objects.get(pk=pk)
                package_outcomes = PackageOutcome.objects.filter(order=order)

                # kunlik trend
                daily_trend = package_outcomes.annotate(date=TruncDate('created_at')).values('date').annotate(
                    total_boxes=Sum('package_quantity'),
                    total_items=Sum(F('package_size') * F('package_quantity'))
                ).order_by('date')
                total_packes = package_outcomes.aggregate(total=Sum('package_quantity'))['total']
                total_quantity = package_outcomes.aggregate(
                    total=Sum(F('package_size') * F('package_quantity')
                              ))['total'] or 0
                fulfillment_percentage = (total_quantity / order.quantity * 100) if order.quantity else 0
                remaining_percentage = 100 - fulfillment_percentage
                data = {
                    'id': order.id,
                    'order_name': order.name or None,
                    'quantity': order.quantity or None,
                    'status': order.status or None,
                    'start_date': order.start_date or None,
                    'end_date': order.end_date or None,
                    'total_quantity': total_quantity,
                    'total_packes': total_packes,
                    'remain': order.quantity - total_quantity,
                    'fulfillment_percentage': round(fulfillment_percentage, 2),
                    'remaining_percentage': round(remaining_percentage, 2),
                    'daily_trend': list(daily_trend),
                    'packaged': [
                        {
                            'package_size': package.package_size,
                            'package_quantity': package.package_quantity,
                            'total_package': package.package_quantity * package.package_size,
                            'packaged_at': package.created_at
                        } for package in package_outcomes.all()
                    ]
                }
                return ApiResponse.success(data=data)
            else:
                branch = request.branch_id
                orders = Orders.objects.filter(branch_id=branch).all()

                branch_data = []
                for order in orders:
                    package_outcomes = PackageOutcome.objects.filter(order=order)

                    total_quantity = package_outcomes.aggregate(
                        total=Sum(F('package_size') * F('package_quantity'))
                    )['total'] or 0

                    fulfillment_percentage = (total_quantity / order.quantity * 100) if order.quantity else 0
                    remaining_percentage = 100 - fulfillment_percentage

                    branch_data.append({
                        'id': order.id,
                        'order_name': order.name or None,
                        'quantity': order.quantity or None,
                        'status': order.status or None,
                        'start_date': order.start_date or None,
                        'end_date': order.end_date or None,
                        'total_quantity': total_quantity,
                        'fulfillment_percentage': round(fulfillment_percentage, 2),
                        'remaining_percentage': round(remaining_percentage, 2),
                    })

                data = branch_data

                return ApiResponse.success(data=data, status=status.HTTP_200_OK)
        except PackageOutcome.DoesNotExist:
            return ApiResponse.error('PackageOutcome not foud',status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)


class PackageTrendView(BaseApiview):
    def get(self, request):
        try:
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            interval = request.GET.get('interval', 'daily')

            filters = {}
            if start_date:
                filters['created_at__gte'] = parse_date(start_date)
            if end_date:
                filters['created_at__lte'] = parse_date(end_date)

            if interval == 'monthly':
                trunc_func = TruncMonth('created_at')
            elif interval == 'yearly':
                trunc_func = TruncYear('created_at')
            else:
                trunc_func = TruncDate('created_at')

            trend_data = PackageOutcome.objects.filter(**filters).annotate(date=trunc_func).values('date').annotate(
                total_boxes=Sum('package_quantity'),
                total_items=Sum(F('package_size') * F('package_quantity'))).order_by('date')

            trend_values = list(trend_data)
            if len(trend_values) >= 2:
                initial_items = trend_values[0]['total_items']
                final_items = trend_values[-1]['total_items']

                change_percentage = ((final_items - initial_items) / initial_items * 100) if initial_items else 0
            else:
                change_percentage = 0

            result = {
                'start_date': start_date,
                'end_date': end_date,
                'interval': interval,
                'trend': trend_values,
                'change_percentage': round(change_percentage, 2),
            }

            return ApiResponse.success(data=result, status=status.HTTP_200_OK)

        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)
