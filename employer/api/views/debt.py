from django.db import transaction
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import Xujalik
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
    permission_classes = [Xujalik]

    def get(self, request):
        branch_id = request.branch_id
        debts = DebtKitchen.objects.filter(branch_id=branch_id).all()
        data = []
        for debt in debts:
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
                'items': [
                    {
                        'id': item.id,
                        'product_name': item.product.name,
                        'market_name': item.market.name,
                        'debt_usd': item.debt_usd,
                        'debt_uzs': item.debt_uzs,
                    } for item in debt.items.all()
                ]
            })
        return ApiResponse.success(data)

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
                usd_rate = data.get('usd_rate')
                debt_date = data.get('debt_date')
                if description is None:
                    return ApiResponse.error('Description must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_date is None:
                    return ApiResponse.error('Debt date must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd > 0 or debt_uzs > 0:
                    return ApiResponse.error('Debt must be zero', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd < 0 and debt_uzs < 0:
                    return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd > 0 and usd_rate <= 0:
                    return ApiResponse.error('Usd rate must be provided', status=status.HTTP_400_BAD_REQUEST)
                debt = DebtKitchen.objects.create(
                    branch_id=branch_id,
                    description=description,
                    created_by_id=created_by_id,
                    debt_usd=debt_usd,
                    debt_uzs=debt_uzs,
                    usd_rate=usd_rate,
                    debt_date=debt_date
                )
                for item in items:
                    DebtKitchenItem.objects.create(
                        debt_id=debt.id,
                        product_id=item['product_id'],
                        market_id=item['market_id'],
                        debt_usd=item('debt_usd', 0),
                        debt_uzs=item('debt_uzs', 0),
                    )
                return ApiResponse.success(debt.id, status=status.HTTP_201_CREATED)

        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            db = DebtKitchen.objects.get(id=pk)
            data = request.data.copy()
            paid_usd = data.get('debt_usd', db.debt_usd)
            paid_uzs = data.get('debt_uzs', db.debt_uzs)
            if paid_usd < 0 and paid_uzs < 0:
                return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
            if paid_usd > 0 or paid_uzs > 0:
                return ApiResponse.error('Debt must be zero', status=status.HTTP_400_BAD_REQUEST)
            db.debt_usd = paid_usd
            db.debt_uzs = paid_uzs
            db.save()
            return ApiResponse.success(db.id, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        try:
            db = DebtKitchen.objects.get(id=pk)
            db.delete()
            return ApiResponse.success('Debt deleted', status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))


class WareHouseDebtView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [Xujalik]

    def get(self, request):
        branch_id = request.branch_id
        debts = WareHouseDebt.objects.filter(branch_id=branch_id).all()
        data = []
        for debt in debts:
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
                'items': [
                    {
                        'id': item.id,
                        'product_name': item.product.name,
                        'market_name': item.market.name,
                        'debt_usd': item.debt_usd,
                        'debt_uzs': item.debt_uzs,
                    } for item in debt.items.all()
                ]
            })
        return ApiResponse.success(data)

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
                usd_rate = data.get('usd_rate')
                debt_date = data.get('debt_date')
                if description is None:
                    return ApiResponse.error('Description must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_date is None:
                    return ApiResponse.error('Debt date must be provided', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd > 0 or debt_uzs > 0:
                    return ApiResponse.error('Debt must be zero', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd < 0 and debt_uzs < 0:
                    return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
                if debt_usd > 0 and usd_rate <= 0:
                    return ApiResponse.error('Usd rate must be provided', status=status.HTTP_400_BAD_REQUEST)
                debt = WareHouseDebt.objects.create(
                    branch_id=branch_id,
                    description=description,
                    created_by_id=created_by_id,
                    debt_usd=debt_usd,
                    debt_uzs=debt_uzs,
                    usd_rate=usd_rate,
                    debt_date=debt_date
                )
                for item in items:
                    WareHouseDebtItem.objects.create(
                        debt_id=debt.id,
                        product_id=item['product_id'],
                        market_id=item['market_id'],
                        debt_usd=item['debt_usd'],
                        debt_uzs=item['debt_uzs']
                    )
                return ApiResponse.success(debt.id, status=status.HTTP_201_CREATED)

        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            db = WareHouseDebt.objects.get(id=pk)
            data = request.data.copy()
            paid_usd = data.get('debt_usd', db.debt_usd)
            paid_uzs = data.get('debt_uzs', db.debt_uzs)
            if paid_usd < 0 and paid_uzs < 0:
                return ApiResponse.error('Debt must be positive', status=status.HTTP_400_BAD_REQUEST)
            if paid_usd > 0 or paid_uzs > 0:
                return ApiResponse.error('Debt must be zero', status=status.HTTP_400_BAD_REQUEST)
            db.debt_usd = paid_usd
            db.debt_uzs = paid_uzs
            db.save()
            return ApiResponse.success(db.id, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        try:
            db = WareHouseDebt.objects.get(id=pk)
            db.delete()
            return ApiResponse.success('Debt deleted', status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))
