from django.db import transaction

from ceo.api.serializers.komunal import GasConsumptionSerializer, ElectricityConsumptionSerializer, \
    WaterConsumptionSerializer, ProfitTaxSerializer
from ceo.api.views.accseptedmodels import CeoRule
from ceo.models import GasConsumption, ElectricityConsumption, WaterConsumption, ProfitTax
from employer.api.response import ApiResponse


class GasConsumptionView(CeoRule):
    """Gaz sarfiyoti CRUD API"""

    def get(self, request):
        try:
            branch_id = request.branch_id

            # Filtrlar
            month = request.GET.get('month')
            year = request.GET.get('year')

            queryset = GasConsumption.objects.filter(branch_id=branch_id)

            if month:
                queryset = queryset.filter(month=month)

            if year:
                queryset = queryset.filter(year=year)

            items = queryset.order_by('-year', '-month')

            data = GasConsumptionSerializer(items, many=True).data
            return ApiResponse.success(data, message='Gaz sarfiyoti ma\'lumotlari', status=200)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id
            data['recorded_by'] = request.user.employee.id

            serializer = GasConsumptionSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Gaz sarfiyoti ma\'lumoti qo\'shildi', status=201)
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            item = GasConsumption.objects.filter(branch_id=branch_id).get(pk=pk)
            data = request.data.copy()

            serializer = GasConsumptionSerializer(item, data=data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Gaz sarfiyoti ma\'lumoti yangilandi')
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except GasConsumption.DoesNotExist:
            return ApiResponse.error(message="Ma'lumot topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)


class ElectricityConsumptionView(CeoRule):
    """Elektr sarfiyoti CRUD API"""

    def get(self, request):
        try:
            branch_id = request.branch_id

            # Filtrlar
            month = request.GET.get('month')
            year = request.GET.get('year')

            queryset = ElectricityConsumption.objects.filter(branch_id=branch_id)

            if month:
                queryset = queryset.filter(month=month)

            if year:
                queryset = queryset.filter(year=year)

            items = queryset.order_by('-year', '-month')

            data = ElectricityConsumptionSerializer(items, many=True).data
            return ApiResponse.success(data, message='Elektr sarfiyoti ma\'lumotlari', status=200)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            print(
                branch_id
            )
            data = request.data.copy()
            data['branch'] = branch_id
            data['recorded_by'] = request.user.employee.id
            print(data)
            serializer = ElectricityConsumptionSerializer(data=data)
            print(serializer)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Elektr sarfiyoti ma\'lumoti qo\'shildi',
                                           status=201)
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            item = ElectricityConsumption.objects.filter(branch_id=branch_id).get(pk=pk)
            data = request.data.copy()

            serializer = ElectricityConsumptionSerializer(item, data=data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Elektr sarfiyoti ma\'lumoti yangilandi')
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except ElectricityConsumption.DoesNotExist:
            return ApiResponse.error(message="Ma'lumot topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)


class WaterConsumptionView(CeoRule):
    """Suv sarfiyoti CRUD API"""

    def get(self, request):
        try:
            branch_id = request.branch_id

            # Filtrlar
            month = request.GET.get('month')
            year = request.GET.get('year')

            queryset = WaterConsumption.objects.filter(branch_id=branch_id)

            if month:
                queryset = queryset.filter(month=month)

            if year:
                queryset = queryset.filter(year=year)

            items = queryset.order_by('-year', '-month')

            data = WaterConsumptionSerializer(items, many=True).data
            return ApiResponse.success(data, message='Suv sarfiyoti ma\'lumotlari', status=200)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id
            data['recorded_by'] = request.user.id

            serializer = WaterConsumptionSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Suv sarfiyoti ma\'lumoti qo\'shildi', status=201)
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            item = WaterConsumption.objects.filter(branch_id=branch_id).get(pk=pk)
            data = request.data.copy()

            serializer = WaterConsumptionSerializer(item, data=data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Suv sarfiyoti ma\'lumoti yangilandi')
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except WaterConsumption.DoesNotExist:
            return ApiResponse.error(message="Ma'lumot topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)


class ProfitTaxView(CeoRule):
    """Foyda solig'i CRUD API"""

    def get(self, request):
        try:
            branch_id = request.branch_id

            # Filtrlar
            month = request.GET.get('month')
            year = request.GET.get('year')

            queryset = ProfitTax.objects.filter(branch_id=branch_id)

            if month:
                queryset = queryset.filter(month=month)

            if year:
                queryset = queryset.filter(year=year)

            items = queryset.order_by('-year', '-month')

            data = ProfitTaxSerializer(items, many=True).data
            return ApiResponse.success(data, message='Foyda solig\'i ma\'lumotlari', status=200)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id
            data['recorded_by'] = request.user.id

            serializer = ProfitTaxSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Foyda solig\'i ma\'lumoti qo\'shildi', status=201)
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            item = ProfitTax.objects.filter(branch_id=branch_id).get(pk=pk)
            data = request.data.copy()

            serializer = ProfitTaxSerializer(item, data=data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Foyda solig\'i ma\'lumoti yangilandi')
            else:
                return ApiResponse.error(message=serializer.errors, status=400)

        except ProfitTax.DoesNotExist:
            return ApiResponse.error(message="Ma'lumot topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)


