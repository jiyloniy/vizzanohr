from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import TruncMonth, TruncYear, TruncDay
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import Xujalik, Xujalik2
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.debt import DebtKitchen, KitchenMarket, DebtKitchenItem, WareHouseDebt, WareHouseDebtItem


class MarketView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik]

    def get(self, request):
        branch_id = request.branch_id
        markets = KitchenMarket.objects.filter(branch_id=branch_id)
        data = []
        for market in markets:
            data.append({
                'id': market.id,
                'name': market.name,
                'description': market.description,
                'contact': market.contact,
            })
        return ApiResponse.success(data)

    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch_id'] = branch_id
            with transaction.atomic():
                market = KitchenMarket.objects.create(**data)
                return ApiResponse.success(market.id, status=status.HTTP_201_CREATED)
        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            market = KitchenMarket.objects.get(id=pk, branch_id=branch_id)
            data = request.data.copy()
            with transaction.atomic():
                market.name = data['name']
                market.description = data['description']
                market.contact = data['contact']
                market.save()
                return ApiResponse.success(market.id, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))


class DebtView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik2]

    def get(self, request):
        branch_id = request.branch_id
        period = request.GET.get('period')
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        market_id = request.GET.get('market_id')

        queryset = DebtKitchen.objects.filter(branch_id=branch_id)

        if market_id:
            queryset = queryset.filter(items__market_id=market_id)

        if start_date:
            queryset = queryset.filter(debt_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(debt_date__lte=end_date)

        if period == 'day':
            queryset = queryset.annotate(period=TruncDay('debt_date'))
        elif period == 'month':
            queryset = queryset.annotate(period=TruncMonth('debt_date'))
        elif period == 'year':
            queryset = queryset.annotate(period=TruncYear('debt_date'))

        total_stats = queryset.aggregate(
            total_debt_usd=Sum('debt_usd'),
            total_debt_uzs=Sum('debt_uzs'),
            total_paid_usd=Sum('paid_usd'),
            total_paid_uzs=Sum('paid_uzs')
        )

        data = []
        for debt in queryset:
            data.append({
                'id': debt.id,
                'name': debt.name,
                'description': debt.description,
                'created_by': debt.created_by.id,
                'debt_usd': debt.debt_usd,
                'debt_uzs': debt.debt_uzs,
                'paid_usd': debt.paid_usd,
                'paid_uzs': debt.paid_uzs,
                'usd_rate': debt.usd_rate,
                'debt_date': debt.debt_date,
                'items': [{
                    'id': item.id,
                    'product_name': item.product.name,
                    'market_name': item.market.name,
                    'market_id': item.market.id,
                    'debt_usd': item.debt_usd,
                    'debt_uzs': item.debt_uzs,
                } for item in debt.items.all()]
            })

        response_data = {
            'debts': data,
            'total_stats': {
                'total_debt_usd': float(total_stats['total_debt_usd'] or 0),
                'total_debt_uzs': float(total_stats['total_debt_uzs'] or 0),
                'total_paid_usd': float(total_stats['total_paid_usd'] or 0),
                'total_paid_uzs': float(total_stats['total_paid_uzs'] or 0),
                'remaining_debt_usd': float(
                    (total_stats['total_debt_usd'] or 0) - (total_stats['total_paid_usd'] or 0)),
                'remaining_debt_uzs': float((total_stats['total_debt_uzs'] or 0) - (total_stats['total_paid_uzs'] or 0))
            }
        }

        return ApiResponse.success(response_data)

    def post(self, request):
        try:
            with transaction.atomic():
                data = request.data.copy()
                items = data.get('items', [])
                if not items:
                    return ApiResponse.error('Items must be provided', status=status.HTTP_400_BAD_REQUEST)
                branch_id = request.branch_id
                description = data.get('description')
                created_by_id = request.user.employee.id
                debt_usd = data.get('debt_usd', 0)
                debt_uzs = data.get('debt_uzs', 0)
                usd_rate = data.get('usd_rate', 0)
                debt_date = data.get('debt_date')
                if description is None:
                    return ApiResponse.error('Description must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_date is None:
                    return ApiResponse.error('Debt date must be provided', status=status.HTTP_400_BAD_REQUEST)

                if debt_usd < 0 and debt_uzs < 0:
                    return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd > 0 and usd_rate <= 0:
                    return ApiResponse.error('Usd rate must be provided', status=status.HTTP_400_BAD_REQUEST)
                debt = DebtKitchen.objects.create(
                    branch_id=branch_id,
                    description=description,
                    created_by_id=created_by_id,
                    debt_usd=0,
                    debt_uzs=0,
                    usd_rate=usd_rate,
                    debt_date=debt_date
                )
                debt.save()
                debt.name = f"Oshxon qardozlik #{debt.id}"
                debt.save()
                debt_usd = 0
                debt_uzs = 0
                for item in items:
                    DebtKitchenItem.objects.create(
                        debt_kitchen_id=debt.id,
                        product_id=item['product_id'],
                        market_id=item['market_id'],
                        debt_usd=item.get('debt_usd', 0),
                        debt_uzs=item.get('debt_uzs', 0),
                    )
                    debt_usd += item['debt_usd']
                    debt_uzs += item['debt_uzs']
                debt.debt_usd = debt_usd
                debt.debt_uzs = debt_uzs
                debt.save()

                data = {
                    'id': debt.id,
                    'name': debt.name,
                }
                print(1)
                return ApiResponse.success(data, status=status.HTTP_201_CREATED)

        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            db = DebtKitchen.objects.get(id=pk)
            data = request.data.copy()
            paid_usd = data.get('paid_usd')
            paid_uzs = data.get('paid_uzs')
            if paid_usd < 0 and paid_uzs < 0:
                return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
            if db.debt_usd < paid_usd:
                return ApiResponse.error("Qarz midori oshib ketishi mumkin emas")
            if db.debt_uzs < paid_uzs:
                return ApiResponse.error("Qarz midori oshib ketishi mumkin emas")
            db.paid_usd = paid_usd
            db.paid_uzs = paid_uzs
            db.save()
            return ApiResponse.success(db.id, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        try:
            with transaction.atomic():
                db = DebtKitchen.objects.get(id=pk)
                db.delete()
                return ApiResponse.success('Debt deleted', status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))


class WareHouseDebtView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik2]

    def get(self, request):
        branch_id = request.branch_id
        period = request.GET.get('period')
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        market_id = request.GET.get('market_id')

        queryset = WareHouseDebt.objects.filter(branch_id=branch_id)

        if market_id:
            queryset = queryset.filter(items__market_id=market_id)

        if start_date:
            queryset = queryset.filter(debt_date__gte=start_date)
        if end_date:
            queryset = queryset.filter(debt_date__lte=end_date)

        if period == 'day':
            queryset = queryset.annotate(period=TruncDay('debt_date'))
        elif period == 'month':
            queryset = queryset.annotate(period=TruncMonth('debt_date'))
        elif period == 'year':
            queryset = queryset.annotate(period=TruncYear('debt_date'))

        total_stats = queryset.aggregate(
            total_debt_usd=Sum('debt_usd'),
            total_debt_uzs=Sum('debt_uzs'),
            total_paid_usd=Sum('paid_usd'),
            total_paid_uzs=Sum('paid_uzs')
        )

        data = []
        for debt in queryset:
            data.append({
                'id': debt.id,
                'name': debt.name,
                'description': debt.description,
                'created_by': debt.created_by.id,
                'debt_usd': debt.debt_usd,
                'debt_uzs': debt.debt_uzs,
                'paid_usd': debt.paid_usd,
                'paid_uzs': debt.paid_uzs,
                'usd_rate': debt.usd_rate,
                'debt_date': debt.debt_date,
                'items': [{
                    'id': item.id,
                    'product_name': item.product.name,
                    'market_name': item.market.name,
                    'market_id': item.market.id,
                    'debt_usd': item.debt_usd,
                    'debt_uzs': item.debt_uzs,
                } for item in debt.items.all()]
            })

        response_data = {
            'debts': data,
            'total_stats': {
                'total_debt_usd': float(total_stats['total_debt_usd'] or 0),
                'total_debt_uzs': float(total_stats['total_debt_uzs'] or 0),
                'total_paid_usd': float(total_stats['total_paid_usd'] or 0),
                'total_paid_uzs': float(total_stats['total_paid_uzs'] or 0),
                'remaining_debt_usd': float(
                    (total_stats['total_debt_usd'] or 0) - (total_stats['total_paid_usd'] or 0)),
                'remaining_debt_uzs': float((total_stats['total_debt_uzs'] or 0) - (total_stats['total_paid_uzs'] or 0))
            }
        }

        return ApiResponse.success(response_data)

    def post(self, request):
        try:
            with transaction.atomic():
                data = request.data.copy()
                items = data.get('items', [])
                if not items:
                    return ApiResponse.error('Items must be provided', status=status.HTTP_400_BAD_REQUEST)
                branch_id = request.branch_id
                description = data.get('description')
                created_by_id = request.user.employee.id

                usd_rate = data.get('usd_rate', 0)
                debt_date = data.get('debt_date')
                if description is None:
                    return ApiResponse.error('Description must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_date is None:
                    return ApiResponse.error('Debt date must be provided', status=status.HTTP_400_BAD_REQUEST)

                debt = WareHouseDebt.objects.create(
                    branch_id=branch_id,
                    description=description,
                    created_by_id=created_by_id,
                    debt_usd=0,
                    debt_uzs=0,
                    usd_rate=usd_rate,
                    debt_date=debt_date
                )
                debt.name = f"Ombor qarzdorlik {debt.id}"
                debt.save()
                debt_usd = 0
                debt_uzs = 0
                for item in items:
                    WareHouseDebtItem.objects.create(
                        debt_warehouse_id=debt.id,
                        product_id=item['product_id'],
                        market_id=item['market_id'],
                        debt_usd=item['debt_usd'],
                        debt_uzs=item['debt_uzs']
                    )
                    debt_usd += item['debt_usd']
                    debt_uzs += item['debt_uzs']
                debt.debt_usd = debt_usd
                debt.debt_uzs = debt_uzs
                debt.save()
                return ApiResponse.success(debt.id, status=status.HTTP_201_CREATED)

        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            with transaction.atomic():
                db = WareHouseDebt.objects.get(id=pk)
                data = request.data.copy()
                paid_usd = data.get('paid_usd', 0)
                paid_uzs = data.get('paid_uzs', 0)
                if paid_usd < 0 and paid_uzs < 0:
                    return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
                if db.debt_usd < paid_usd:
                    return ApiResponse.error('Jami qarzdan katta bo`lishi mumkin emas')
                if db.debt_uzs < paid_uzs:
                    return ApiResponse.error('Jami qarzdan katta bo`lishi mumkin emas')
                db.paid_usd = paid_usd
                db.paid_uzs = paid_uzs
                db.save()
                return ApiResponse.success(db.id, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        try:
            with transaction.atomic():
                db = WareHouseDebt.objects.get(id=pk)
                db.delete()
                return ApiResponse.success('Debt deleted', status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))
