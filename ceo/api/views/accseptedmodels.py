from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from rest_framework.views import APIView
from employer.models.mdoels2 import OrderModels, OrderSubModels, Orders
class ModelsCeo(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        branchd_id = request.branch_id
        oreder = Orders.objects.filter(branch_id = branchd_id).select_related('branch').all()
        datas = []
        for order in oreder:
            data = {
                'id': order.id,
                'name': order.name,
                'start_date': order.start_date if order.start_date else None,
                'end_date': order.end_date if order.end_date else None,
                'status': order.status if order.status else None,
                'quantity':order.quantity if order.quantity else None,
                'price':order.price if order.price else None,
                'models': [
                    {
                      'id' : model.pk if model.pk else None,
                       'name':model.model.name if model.model.name else None,
                        'rasxod':model.rasxod if model.rasxod else None,
                        'status':model.status if model.status else None,
                         'submodels':[
                             {
                                
                             } for submodel in OrderSubModels.objects.filter(model_id = model.pk).all()
                         ]
                    } for model in OrderModels.objects.filter(order_id = order.id).all()
                ] 
            }
            datas.append(data)
        return ApiResponse.success(datas)