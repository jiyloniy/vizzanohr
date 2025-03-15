from django.db.models import Sum, Count, F, ExpressionWrapper, FloatField, Case, When
from django.db.models.functions import TruncMonth, TruncYear, TruncDay
from rest_framework.views import APIView

from authenticate.roles import Xujalik
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.debt import DebtKitchen, KitchenMarket, DebtKitchenItem


class KitchenDebtAnalyticsView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik]

    def get(self, request):
        branch_id = request.branch_id
        period_type = request.GET.get('period', 'month')
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        queryset = DebtKitchen.objects.filter(branch_id=branch_id)

        if start_date:
            queryset = queryset.filter(debt_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(debt_date__lte=end_date)

        # Annotate the period based on debt_date before using it in values
        if period_type == 'day':
            queryset = queryset.annotate(period=TruncDay('debt_date'))
        elif period_type == 'month':
            queryset = queryset.annotate(period=TruncMonth('debt_date'))
        else:  # year
            queryset = queryset.annotate(period=TruncYear('debt_date'))

        period_stats = queryset.values('period').annotate(
            total_debt_usd=Sum('debt_usd'),
            total_debt_uzs=Sum('debt_uzs'),
            total_paid_usd=Sum('paid_usd'),
            total_paid_uzs=Sum('paid_uzs'),
            debt_count=Count('id'),
            remaining_debt_usd=ExpressionWrapper(
                F('total_debt_usd') - F('total_paid_usd'),
                output_field=FloatField()
            ),
            remaining_debt_uzs=ExpressionWrapper(
                F('total_debt_uzs') - F('total_paid_uzs'),
                output_field=FloatField()
            ),
            payment_percentage=ExpressionWrapper(
                Case(
                    When(total_debt_usd__gt=0,
                         then=ExpressionWrapper(
                             (F('total_paid_usd') * 100.0) / F('total_debt_usd'),
                             output_field=FloatField()
                         )),
                    default=0,
                    output_field=FloatField()
                ),
                output_field=FloatField()
            )
        ).order_by('period')

        total_stats = queryset.aggregate(
            total_debt_usd=Sum('debt_usd'),
            total_debt_uzs=Sum('debt_uzs'),
            total_paid_usd=Sum('paid_usd'),
            total_paid_uzs=Sum('paid_uzs'),
            total_count=Count('id')
        )

        # Convert Decimal to float for calculations
        total_debt_usd = float(total_stats['total_debt_usd'] or 0)
        total_paid_usd = float(total_stats['total_paid_usd'] or 0)

        response_data = {
            'period_stats': [{
                'period': stat['period'],
                'total_debt_usd': float(stat['total_debt_usd'] or 0),
                'total_debt_uzs': float(stat['total_debt_uzs'] or 0),
                'total_paid_usd': float(stat['total_paid_usd'] or 0),
                'total_paid_uzs': float(stat['total_paid_uzs'] or 0),
                'remaining_debt_usd': float(stat['remaining_debt_usd'] or 0),
                'remaining_debt_uzs': float(stat['remaining_debt_uzs'] or 0),
                'debt_count': stat['debt_count'],
                'payment_percentage': float(stat['payment_percentage'] or 0)
            } for stat in period_stats],
            'total_stats': {
                'total_debt_usd': total_debt_usd,
                'total_debt_uzs': float(total_stats['total_debt_uzs'] or 0),
                'total_paid_usd': total_paid_usd,
                'total_paid_uzs': float(total_stats['total_paid_uzs'] or 0),
                'total_count': total_stats['total_count'],
                'overall_payment_percentage': (
                    (total_paid_usd * 100.0 / total_debt_usd)
                    if total_debt_usd > 0
                    else 0
                )
            }
        }

        return ApiResponse.success(response_data)


class KitchenMarketAnalyticsView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik]

    def get(self, request):
        branch_id = request.branch_id
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        markets = KitchenMarket.objects.filter(branch_id=branch_id)
        market_stats = []

        for market in markets:
            debt_items = DebtKitchenItem.objects.filter(
                market=market,
                debt_kitchen__branch_id=branch_id
            )

            if start_date:
                debt_items = debt_items.filter(debt_kitchen__debt_date__gte=start_date)
            if end_date:
                debt_items = debt_items.filter(debt_kitchen__debt_date__lte=end_date)

            stats = debt_items.aggregate(
                total_debt_usd=Sum('debt_usd'),
                total_debt_uzs=Sum('debt_uzs'),
                total_paid_usd=Sum('debt_kitchen__paid_usd'),
                total_paid_uzs=Sum('debt_kitchen__paid_uzs'),
                transaction_count=Count('id')
            )

            # Convert Decimal to float for calculations
            total_debt_usd = float(stats['total_debt_usd'] or 0)
            total_paid_usd = float(stats['total_paid_usd'] or 0)
            
            remaining_debt_usd = total_debt_usd - total_paid_usd
            remaining_debt_uzs = float(stats['total_debt_uzs'] or 0) - float(stats['total_paid_uzs'] or 0)
            payment_percentage = (
                (total_paid_usd * 100.0 / total_debt_usd)
                if total_debt_usd > 0
                else 0
            )

            product_stats = debt_items.values(
                'product__name'
            ).annotate(
                total_debt_usd=Sum('debt_usd'),
                total_debt_uzs=Sum('debt_uzs'),
                purchase_count=Count('id')
            ).order_by('-total_debt_usd')[:5]

            market_stats.append({
                'market_id': market.id,
                'market_name': market.name,
                'total_debt_usd': total_debt_usd,
                'total_debt_uzs': float(stats['total_debt_uzs'] or 0),
                'total_paid_usd': total_paid_usd,
                'total_paid_uzs': float(stats['total_paid_uzs'] or 0),
                'remaining_debt_usd': remaining_debt_usd,
                'remaining_debt_uzs': remaining_debt_uzs,
                'payment_percentage': payment_percentage,
                'transaction_count': stats['transaction_count'],
                'top_products': [{
                    'product_name': product['product__name'],
                    'total_debt_usd': float(product['total_debt_usd'] or 0),
                    'total_debt_uzs': float(product['total_debt_uzs'] or 0),
                    'purchase_count': product['purchase_count']
                } for product in product_stats]
            })

        return ApiResponse.success({
            'market_stats': sorted(market_stats, key=lambda x: x['total_debt_usd'], reverse=True)
        })
