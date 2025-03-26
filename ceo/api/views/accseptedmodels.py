from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.db.models.functions import ExtractYear
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from ceo.api.serializers.calendar import CalendarSerializer
from ceo.models import Calendar
from employer.api.response import ApiResponse
from employer.models.mdoels2 import Orders, OrderSubmodelSpend, Tarifications


class CeoRule(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]


class ModelsCeo(CeoRule):

    def get(self, request):
        try:
            branchd_id = request.branch_id

            orders = Orders.objects.filter(branch_id=branchd_id).select_related('branch').all()
            data_list = []
            for order in orders:
                total_amount = \
                    OrderSubmodelSpend.objects.filter(submodel__order_model__order=order).aggregate(Sum('summa'))[
                        'summa__sum']
                total_second = \
                    OrderSubmodelSpend.objects.filter(submodel__order_model__order=order).aggregate(
                        Sum('seconds'))[
                        'seconds__sum']

                data = {
                    'id': order.id,
                    'name': order.name if order.name else '',
                    'quantity': order.quantity if order.quantity else 0,
                    'status': order.status if order.status else None,
                    'start_date': order.start_date if order.start_date else None,
                    'end_date': order.end_date if order.end_date else None,
                    'price': order.price if order.price else 0.0,
                    'total_amount': total_amount,
                    'total_seconds': total_second,
                    'models': [
                        {
                            'id': order_model.id,
                            'name': order_model.model.name if order_model.model.name else '',
                            'rasxod': order_model.rasxod if order_model.rasxod else 0.0,
                            'status': order_model.status if order_model.status else False,
                            'sub_models': [
                                {
                                    'id': submodel.id,
                                    'name': submodel.submodel.name,
                                    'technology': {
                                        'spends': [
                                            {
                                                'id': spend.id,
                                                'second': spend.seconds if spend.seconds else 0.0,
                                                'summa': spend.summa if spend.summa else '',
                                            } for spend in
                                            OrderSubmodelSpend.objects.filter(submodel_id=submodel.id).all()
                                        ],
                                        'tarification': [
                                            {
                                                'name': tarif.name if tarif.name else '',
                                                'second': tarif.second if tarif.second else '',
                                                'summa': tarif.summa if tarif.summa else '',
                                                'code': tarif.code if tarif.code else '',
                                            } for tarif in
                                            Tarifications.objects.filter(tarification_category__submodel=submodel).all()

                                        ]
                                    }
                                } for submodel in order_model.order_submmodel_order.all()
                            ]
                        } for order_model in order.order_models.all()
                    ]
                }
                data_list.append(data)
            return ApiResponse.success(data_list)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            rasxod = request.data.get('rasxod')
            order = Orders.objects.get(pk=pk)
            data = []
            for models in order.order_models.all():
                if rasxod:
                    models.rasxod = rasxod
                models.status = not models.status
                models.save()
                data.append({
                    'id': models.id,
                    'name': models.model.name if models.model else '',
                    'status': models.status if models.status else False,
                })
            return ApiResponse.success(data, status=200)
        except Orders.DoesNotExist:
            return ApiResponse.error(message="Order does not exist", status=404)


class YearsView(CeoRule):
    def get(self, request):
        try:
            branch_id = request.branch_id
            calendars = Calendar.objects.filter(branch_id=branch_id).annotate(year=ExtractYear('date')).values_list(
                'year', flat=True).distinct()
            return ApiResponse.success(calendars, message='yilmisan yil', status=200)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)


class CalendarView(CeoRule):
    def get(self, request):
        try:
            branch_id = request.branch_id
            current_year = date.today().year
            year = request.GET.get('year', current_year)
            calendar = Calendar.objects.filter(branch_id=branch_id).filter(date__year=year).all()
            datas = CalendarSerializer(calendar, many=True).data
            return ApiResponse.success(datas, message='yilmisan yil', status=200)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id
            serializer = CalendarSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, status=201)
            else:
                return ApiResponse.error(message=str(serializer.errors), status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            calendar = Calendar.objects.filter(branch_id=branch_id).get(pk=pk)
            serializer = CalendarSerializer(calendar, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data)
            else:
                return ApiResponse.error(message=str(serializer.errors), status=400)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)
