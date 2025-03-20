from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.employee import EmployeerSer2
from employer.models.models import Employees


class EmployerList(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        try:
            branch_id = request.branch_id
            employees = Employees.objects.filter(branch_id=branch_id).all()
            data = EmployeerSer2(data=employees, many=True).data
            return ApiResponse.success(data=data)
        except Exception as e:
            return ApiResponse.error(e)
