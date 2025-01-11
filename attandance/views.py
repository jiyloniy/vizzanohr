from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication
from user.models import Lid
from .models import Employees
from .serialaizers import EmlpyerSerializer, EmployeePartialUpdateSerializer


class CustomPagination(PageNumberPagination):
    page_size = 2
    page_size_query_param = 'page_size'
    max_page_size = 100


#
class EmployerView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]
    serializer_class = EmlpyerSerializer
    pagination_class = CustomPagination
    queryset = Employees.objects.filter(status='working').all().order_by('-updated_at')

    def post(self, request):
        data = request.data
        print(data)
        serializer = self.serializer_class(data=data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=201)
        return Response(serializer.errors, status=400)

    def get(self, request):
        # Queryset with filtering

        # Apply filtering
        query: object = self.queryset
        print('query', query)
        query = self.queryset.filter(branch_id=request.user.employees.branch_id)
        search_query = request.query_params.get('search', '').strip()
        if search_query:
            # Perform an exact or very close match search
            query = self.queryset.filter(
                Q(name__iexact=search_query) |  # Exact name match (case-insensitive)
                Q(name__istartswith=search_query) |  # Starts with search query
                Q(phone__icontains=search_query) |  # Phone contains search
                Q(user__username__iexact=search_query) |
                Q(passport_number__icontains=search_query) |
                Q(passport_number__contains=search_query) |
                Q(passport_number__iexact=search_query)  # Passport number contains search
            )
        # Pagination
        paginator = self.pagination_class()
        paginated_queryset = paginator.paginate_queryset(query, request)

        # Prepare response data
        response_data = []
        for employee in paginated_queryset:
            try:
                employee_data = {
                    "id": employee.id,
                    "name": employee.name if employee.name else None,
                    "phone": employee.phone if employee.phone else None,
                    "group": employee.group.name if employee.group else None,
                    "user": {
                        "username": employee.user.username if employee.user else None,
                        "role": employee.user.role.name if employee.user and employee.user.role else None
                    },
                    "payment_type": employee.payment_type if employee.payment_type else None,
                    "salary": employee.salary if employee.salary else None,
                    "hiring_date": employee.hiring_date if employee.hiring_date else None,
                    "status": employee.status if employee.status else None,
                    "img": str(employee.img) if employee.img else None,
                    "address": employee.address if employee.address else None,
                    "passport_number": employee.passport_number if employee.passport_number else None,
                    "comment": employee.comment if employee.comment else None,
                }
                response_data.append(employee_data)
            except Exception as e:
                print(f"Error processing employee {employee.id}: {e}")
                return Response(f'Error processing employee {employee.id}: {e}')

        # Return paginated response
        return paginator.get_paginated_response(response_data)


class BlackListView(EmployerView):
    queryset = Employees.objects.filter(status='kicked').all()


#
# class PendingView(EmployerView):
#     queryset = Employees.objects.filter(status='pending').all()
#

class EmployerDetail(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]
    serializer_class = EmlpyerSerializer

    def get(self, request, pk):
        data = Employees.objects.get(id=pk)
        serializer = self.serializer_class(data)
        return Response(serializer.data)

    def patch(self, request, pk):
        print('Employer pacthdata -->>', request.data)
        try:
            # Ob'ektni topamiz
            employer = Employees.objects.get(pk=pk)
        except Employees.DoesNotExist:
            return Response({"error": "Employer not found"}, status=status.HTTP_404_NOT_FOUND)

        # Ob'ektni validatsiya qilish uchun serializer yaratamiz
        serializer = EmployeePartialUpdateSerializer(employer, data=request.data, partial=True)

        # Validatsiya tekshiruvi
        if serializer.is_valid():
            try:
                with transaction.atomic():  # Xatolarni boshqarish uchun atomik tranzaktsiya
                    serializer.save()
                return Response(serializer.data, status=status.HTTP_200_OK)
            except Exception as e:
                return Response({"error": f"An error occurred: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        else:
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class LengthsView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        hodim = Employees.objects.filter(status='working', branch_id=request.user.employees.branch_id).count()
        lids_active = Lid.objects.filter(
            status='active'
        ).count()
        return Response({'hodim': hodim, 'lids_active': lids_active})

#
#