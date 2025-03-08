from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from rest_framework.views import APIView
from employer.models.mdoels2 import OrderModels, OrderSubModels, Orders, Tarifications


class ModelsCeo(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        branchd_id = request.branch_id
        oreder = Orders.objects.filter(branch_id = branchd_id).select_related('branch').all()
        datas = []
        for order in oreder:
            models = OrderModels.objects.filter(order = order).all()
            sub_models = OrderSubModels.objects.filter(order_model__order=order).all()
            tarifications = Tarifications.objects.filter(tarification_category__submodel__order_model__order=order).all()
            
        return ApiResponse.success(datas)
        return ApiResponse.success(datas)