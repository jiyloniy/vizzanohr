from employer.api.response import ApiResponse
from employer.api.serializer.order import OrderModelSerializer
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import Orders, OrderModels


class OrderModelView(BaseEmployeeView):

    def get(self, request):
        try:
            branch_id = request.branch_id
            orders = Orders.objects.filter(branch_id=branch_id).all().values_list('id', flat=True)
            order_models = OrderModels.objects.filter(order_id__in=orders).all()
            # order_sizes = OrderSizes.objects.filter(order_model__model_id__in=order_models).all().values_list('id',flat=True)
            # order_submodel = OrderSubModels.objects.filter(order_id__in=orders).all().values_list('id',flat=True)
            data = OrderModelSerializer(order_models, many=True).data
            return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))
