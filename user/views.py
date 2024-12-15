from authenticate.roles import IsHr,IsHrOrAnonim
from rest_framework.views import APIView
from user.models import Role, Lid
from rest_framework.response import Response
from .serialazier import RoleSerializer, LidSerializer
from authenticate.utils import PHPJWTAuthentication


class RoleView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    serializer_class = RoleSerializer
    queryset = Role.objects.all()
    permission_classes = [IsHr]

    def get(self, request):
        query = Role.objects.all()
        serializer = self.serializer_class(query, many=True)
        return Response(serializer.data)


class LidCreateView(APIView):
    authentication_classes = []
    serializer_class = LidSerializer
    permission_classes = [IsHrOrAnonim]
    def post(self,request):
        serializer = self.serializer_class(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data,status=201)
        return Response(serializer.errors,status=400)
    def get(self,request):
        query  = Lid.objects.all()
        serializer = self.serializer_class(query,many=True)
        return Response(serializer.data)
