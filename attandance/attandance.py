from rest_framework.response import Response
from rest_framework.views import APIView
from .serialaizers import AttendanceCheckInSerializer, AttendanceCheckOutSerializer
from authenticate.utils import PHPJWTAuthentication
from authenticate.roles import IsHr


class BaseAttendanceView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [IsHr]
    serializer_class = None  # To be defined in child classes

    def post(self, request):
        data = request.data  # Changed from request.date to request.data
        serializer = self.serializer_class(data=data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)


class CheckinView(BaseAttendanceView):
    serializer_class = AttendanceCheckInSerializer


class CheckOutView(BaseAttendanceView):
    serializer_class = AttendanceCheckOutSerializer
