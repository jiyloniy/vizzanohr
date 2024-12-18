from rest_framework.views import APIView
from .serialaizers import GroupSerializer
from .models import Group
from rest_framework.response import Response
from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication
from pprint import pprint

class GroupView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        queryset = Group.objects.filter(department__branch=request.user.employees.branch_id).all().order_by('id')
        serializer = GroupSerializer(queryset, many=True)
        pprint(serializer.data)
        print('111111111111111111111111111111111111111', type(serializer.data))
        return Response(serializer.data)

#