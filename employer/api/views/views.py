from decimal import Decimal
from typing import Dict, Any

from django.db.models import Q
from django.db.transaction import atomic
from django.http import QueryDict
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication
from employer.api.constants import EmployerType, ReserveStatus, EmployerStatus, PymentType
from employer.api.response import ApiResponse
from employer.api.serializer.departments import DepartmentSerializer, GroupSerializer
from employer.api.serializer.employee import EmployeePartialUpdateSerializer, EmployeeListSerializer, EmlpyerSerializer, \
    EmployeeListSerializer2
from employer.models.models import Employees
from employer.models.models import Group, Departament


class QueryDictHandler:
    @staticmethod
    def to_dict(query_dict: QueryDict) -> Dict[str, Any]:
        """Convert QueryDict to regular dictionary with proper type conversion"""
        data = {}
        for key in query_dict:
            value = query_dict.getlist(key)
            # Handle single value lists
            if len(value) == 1:
                value = value[0]

            # Convert numeric strings to appropriate types
            if isinstance(value, str):
                # Handle decimal values
                if '.' in value and value.replace('.', '').isdigit():
                    try:
                        value = Decimal(value)
                    except:
                        pass
                # Handle integer values
                elif value.isdigit():
                    value = int(value)

            data[key] = value

        return data


class BaseEmployeeView(APIView):
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get_queryset(self, branch_id, *args, **kwargs):
        return Employees.objects.filter(
            branch_id=branch_id,
        )


class DepartmentView(BaseEmployeeView):
    serializer_class = DepartmentSerializer
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get_queryset(self, branch_id, *args, **kwargs):
        departments = Departament.objects.filter(branch_id=branch_id)
        return departments

    def get(self, request, *args, **kwargs):
        branch_id = request.branch_id

        departments = self.get_queryset(branch_id)
        return ApiResponse.success(
            DepartmentSerializer(departments, many=True).data,
        )


class GroupView(BaseEmployeeView):
    serializer_class = GroupSerializer
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get_queryset(self, department_id, *args, **kwargs):
        groups = Group.objects.filter(department_id=department_id)
        return groups

    def get(self, request, pk):
        branch_id = request.branch_id
        groups = self.get_queryset(pk)
        return ApiResponse.success(
            GroupSerializer(groups, many=True).data,
        )


class EmployeeListCreateView(BaseEmployeeView):
    def get(self, request):
        branch_id = request.user.employee.branch.id
        queryset = self.get_queryset(branch_id)
        if request.user.role.name.lower() != 'ceo':
            serializer = EmployeeListSerializer(queryset, many=True)
        else:
            serializer = EmployeeListSerializer2(queryset, many=True)
        return ApiResponse.success(serializer.data)

    def post(self, request):
        branch_id = request.user.employee.branch.id
        if branch_id:
            data = request.data.copy()  # Create mutable copy
            data['branch_id'] = branch_id

            serializer = EmlpyerSerializer(data=data)
            if serializer.is_valid(raise_exception=True):
                try:
                    with atomic():
                        employee = serializer.save()
                        # Serialize single employee instance
                        if request.user.role.name.lower() != 'ceo':
                            response_serializer = EmployeeListSerializer(employee)
                        else:
                            response_serializer = EmployeeListSerializer2(employee)

                        return ApiResponse.success(
                            response_serializer.data,
                            status=status.HTTP_201_CREATED
                        )
                except Exception as e:
                    return ApiResponse.error(
                        {'detail': str(e)},
                        status=status.HTTP_400_BAD_REQUEST
                    )

            return ApiResponse.error(
                serializer.errors,
                status=status.HTTP_400_BAD_REQUEST
            )

        return ApiResponse.error(
            'branch_id not provided',
            status=status.HTTP_400_BAD_REQUEST
        )


class EmployeeDetailView(BaseEmployeeView):
    def get_object(self, pk):
        return get_object_or_404(Employees, pk=pk)

    def get(self, request, pk):
        branch_id = request.user.employee.branch.id
        employee = self.get_object(pk)
        if employee.branch_id != branch_id:
            raise ApiResponse.error(
                {'detail': 'Employee not found branch id not match'},
            )
        if request.user.role.name.lower() == 'ceo':
            serializer = EmployeeListSerializer(employee)
        else:
            serializer = EmployeeListSerializer2(employee)
        return Response(serializer.data)

    def patch(self, request, pk):
        employee = self.get_object(pk, )
        serializer = EmployeePartialUpdateSerializer(
            employee,
            data=request.data,
            partial=True,
            context={'request': request}
        )

        if serializer.is_valid():
            try:
                with atomic():
                    employee = serializer.save()
                    if request.user.role.name.lower() != 'ceo':
                        serializer = EmployeeListSerializer(employee)
                    else:
                        serializer = EmployeeListSerializer2(employee)
                    return ApiResponse.success(serializer.data)
            except Exception as e:
                return ApiResponse.error(
                    {'detail': str(e)},
                    status=status.HTTP_400_BAD_REQUEST
                )
        return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# For bulk operations if needed
class EmployeeBulkUpdateView(BaseEmployeeView):
    def put(self, request):
        employee_ids = request.data.get('employee_ids', [])
        update_data = request.data.get('update_data', {})

        if not employee_ids or not update_data:
            return ApiResponse.error(
                {'detail': 'Both employee_ids and update_data are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            with atomic():
                employees = Employees.objects.filter(
                    branch_id=request.branch_id,
                    id__in=employee_ids
                )
                updated_count = employees.update(**update_data)

                return ApiResponse.success({
                    'detail': f'Successfully updated {updated_count} employees'
                })
        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class EmployeeFilterView(BaseEmployeeView):
    serializer_class = EmployeeListSerializer

    def get(self, request):
        """
        Xodimlarni type va status bo'yicha filtrlash.

        Filterlar:
        - type: aup, simple
        - status: active, inactive, reserv
        - payment_type: hourly, piece_work
        - reserve_status: training, completed


        """
        try:
            # Branch ID ni olish
            branch_id = request.user.employee.branch.id

            # Asosiy queryset (faqat shu branch xodimlari)
            queryset = self.get_queryset(branch_id)

            # Request dan filterlarni olish
            emp_type = request.query_params.get('type')
            emp_status = request.query_params.get('status')
            payment_type = request.query_params.get('payment_type')
            reserve_status = request.query_params.get('reserve_status')

            # Type bo'yicha filtrlash
            if emp_type:
                if emp_type not in [EmployerType.AUP, EmployerType.SIMPLE]:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri type parametri"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                queryset = queryset.filter(type=emp_type)

                # AUP xodimlar uchun qo'shimcha filter
                if emp_type == EmployerType.AUP:
                    queryset = queryset.filter(aup_employees__isnull=False)

                # Oddiy xodimlar uchun qo'shimcha filter
                elif emp_type == EmployerType.SIMPLE:
                    queryset = queryset.filter(simple_employees__isnull=False)

            # Status bo'yicha filtrlash
            if emp_status:
                if emp_status not in [EmployerStatus.ACTIVE, EmployerStatus.INACTIVE, EmployerStatus.RESERVE]:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri status parametri"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                queryset = queryset.filter(status=emp_status)

                # Rezerv xodimlar uchun qo'shimcha filter
                if emp_status == EmployerStatus.RESERVE and reserve_status:
                    if reserve_status not in [ReserveStatus.TRAINING, ReserveStatus.COMPLETED]:
                        return ApiResponse.error(
                            {"detail": "Noto'g'ri reserve_status parametri"},
                            status=status.HTTP_400_BAD_REQUEST
                        )
                    queryset = queryset.filter(
                        reserve_employees__status=reserve_status
                    )

            # To'lov turi bo'yicha filtrlash
            if payment_type:
                if payment_type not in [PymentType.HOURLY, PymentType.PIECE_WORK]:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri payment_type parametri"},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                queryset = queryset.filter(payment_type=payment_type)

                # Soatbay ishlaydigan xodimlar uchun
                if payment_type == PymentType.HOURLY:
                    queryset = queryset.filter(
                        Q(simple_employees__isnull=False) |
                        Q(aup_employees__isnull=False)
                    )

            # Natijalarni serializer orqali qaytarish
            serializer = self.serializer_class(queryset, many=True)

            # Statistika qo'shish
            stats = {
                "total_count": queryset.count(),
                "type_distribution": {
                    "aup": queryset.filter(type=EmployerType.AUP).count(),
                    "simple": queryset.filter(type=EmployerType.SIMPLE).count()
                },
                "status_distribution": {
                    "active": queryset.filter(status=EmployerStatus.ACTIVE).count(),
                    "inactive": queryset.filter(status=EmployerStatus.INACTIVE).count(),
                    "reserve": queryset.filter(status=EmployerStatus.RESERVE).count()
                },
                "payment_type_distribution": {
                    "hourly": queryset.filter(payment_type=PymentType.HOURLY).count(),
                    "piece_work": queryset.filter(payment_type=PymentType.PIECE_WORK).count()
                }
            }

            return ApiResponse.success({
                "employees": serializer.data,
                "statistics": stats
            })

        except Exception as e:
            return ApiResponse.error(
                {"detail": str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )
