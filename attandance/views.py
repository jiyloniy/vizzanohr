from django.db import transaction
from django.db.models import Q
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication
from user.models import Lid
from .models import Employees
from .serialaizers import EmlpyerSerializer, EmployeePartialUpdateSerializer, EmployeeListSerializer


class CustomPagination(PageNumberPagination):
    page_size = 2
    page_size_query_param = 'page_size'
    max_page_size = 100


class EmployerView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]
    serializer_class = EmlpyerSerializer
    pagination_class = CustomPagination
    queryset = Employees.objects.filter(status='working').all().order_by('-updated_at')
    list_serializer_class = EmployeeListSerializer

    def post(self, request):
        try:
            serializer = self.serializer_class(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=201)
            return Response(serializer.errors, status=400)
        except Exception as e:
            return Response({'error': str(e)}, status=400)

    def get(self, request):
        try:
            # Branch filter
            query = self.queryset.filter(
                branch_id=request.user.employees.branch_id
            ).select_related('group', 'user', 'user__role')

            # Search
            search_query = request.query_params.get('search', '').strip()
            if search_query:
                query = query.filter(
                    Q(name__iexact=search_query) |
                    Q(name__istartswith=search_query) |
                    Q(phone__icontains=search_query) |
                    Q(user__username__iexact=search_query) |
                    Q(passport_number__icontains=search_query) |
                    Q(passport_number__contains=search_query) |
                    Q(passport_number__iexact=search_query)
                ).distinct()

            # Pagination
            paginator = self.pagination_class()
            paginated_queryset = paginator.paginate_queryset(query, request)

            # Serialize
            serializer = self.list_serializer_class(
                paginated_queryset,
                many=True
            )

            return paginator.get_paginated_response(serializer.data)

        except Exception as e:
            return Response({'error': str(e)}, status=500)


class BlackListView(EmployerView):
    queryset = Employees.objects.filter(status='kicked').all()


class EmployerDetail(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]
    serializer_class = EmlpyerSerializer

    def get(self, request, pk):
        try:
            employee = Employees.objects.get(id=pk)
            serializer = self.serializer_class(employee)
            return Response(serializer.data)
        except Employees.DoesNotExist:
            return Response({"error": "Employee not found"}, status=404)
        except Exception as e:
            return Response({"error": str(e)}, status=500)

    def patch(self, request, pk):
        try:
            employee = Employees.objects.get(pk=pk)
            serializer = EmployeePartialUpdateSerializer(employee, data=request.data, partial=True)

            if serializer.is_valid():
                with transaction.atomic():
                    serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=400)

        except Employees.DoesNotExist:
            return Response({"error": "Employee not found"}, status=404)
        except Exception as e:
            return Response({"error": str(e)}, status=500)


class LengthsView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        try:
            hodim = Employees.objects.filter(
                status='working',
                branch_id=request.user.employees.branch_id
            ).count()

            lids_active = Lid.objects.filter(status='active').count()

            return Response({
                'hodim': hodim,
                'lids_active': lids_active
            })
        except Exception as e:
            return Response({"error": str(e)}, status=500)
