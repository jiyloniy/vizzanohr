from django.db.models import Sum, F
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import OrderModels, Orders, OrderSubModels, OrderSizes, OrderPrintingTimes, SewigOutputs, \
    PackageOutcome, OrderGroup, Item


class ProductionProgressView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        try:
            branch_id = request.branch_id
            orders = Orders.objects.filter(branch_id=branch_id).all()
            data_list = []
            model_ids = OrderModels.objects.all().values_list('id', flat=True)
            sub_models = OrderSubModels.objects.all().values_list('id', flat=True)
            sizes_list = OrderSizes.objects.all().values_list('id', flat=True)
            items = Item.objects.all().values_list('id', flat=True)
            consturkors = OrderPrintingTimes.objects.all().values_list('id', flat=True)

            for order in orders:
                avg = SewigOutputs.objects.filter(order_submodel__order_model__order=order).aggregate(
                    total=Sum('quantity'))['total'] or 0
                sub_models_count = OrderSubModels.objects.filter(order_model__order=order).count()
                package = PackageOutcome.objects.filter(order=order).aggregate(
                    total=Sum(
                        F('package_size') * F('package_quantity')
                    )
                )['total'] or 0

                # Avoid division by zero
                avg_quantity = avg / sub_models_count if sub_models_count > 0 else 0

                data = {
                    'contragent_id': order.contragent_id if hasattr(order, 'contragent_id') else None,
                    'contragen_name': order.contragent.name if hasattr(order, 'contragent') else None,
                    'order_id': order.id,
                    'order_name': order.name if hasattr(order, 'name') else None,
                    'quantity': order.quantity if hasattr(order, 'quantity') else None,
                    'status': order.status if hasattr(order, 'status') else None,
                    'start_date': order.start_date if hasattr(order, 'start_date') else None,
                    'end_date': order.end_date if hasattr(order, 'end_date') else None,
                    'rasxod': order.rasxod if hasattr(order, 'rasxod') else None,
                    'price': order.price if hasattr(order, 'price') else None,
                    'models': [
                        {
                            'name': model.model.name if model.model.name else None,
                            'submodels': [
                                {
                                    'name': submodel.submodel.name if submodel.submodel.name else None,
                                    'group_info': [
                                        {
                                            'group_name': group.group.name,
                                            'responsible_name': group.group.responsible_user.employee.name
                                            if hasattr(group.group.responsible_user, 'employee') else None
                                        } for group in OrderGroup.objects.filter(submodel=submodel).all()
                                    ]
                                } for submodel in OrderSubModels.objects.filter(order_model=model).all()
                                if submodel.submodel.pk in sub_models
                            ],
                            'quantity_sizes': [
                                {
                                    'size_name': sizes.size.name if sizes.size.name else None,
                                    'quantity': sizes.quantity,
                                } for sizes in OrderSizes.objects.filter(order_model=model).all()
                                if sizes.size.pk in sizes_list
                            ],
                            'material': model.material.name if model.material.id in items else '',
                        } for model in order.order_models.all() if model.model.pk in model_ids
                    ],
                    'construktor': [
                        {
                            'planned_time': printing.planned_time,
                            'actual_time': printing.actual_time,
                            'status': printing.status,
                            'comment': printing.comment,
                        } for printing in order.orderprintingtimes_set.all() if printing.id in consturkors
                    ],
                    'sewing': [
                        {
                            'name': submodel.submodel.name if submodel.submodel.name else None,
                            'quantity':
                                SewigOutputs.objects.filter(order_submodel=submodel).aggregate(total=Sum('quantity'))[
                                    'total'] or 0,
                        } for submodel in OrderSubModels.objects.filter(order_model__order=order).all()
                        if submodel.submodel.pk in sub_models
                    ],
                    "avg_sewing_quantity": avg_quantity,
                    'pacage': package,
                }
                data_list.append(data)

            return ApiResponse.success(data_list)

        except Exception as e:
            return ApiResponse.error(str(e))