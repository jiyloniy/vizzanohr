from django.db import connection, DatabaseError
from django.db.models import Q
from django.db.transaction import atomic
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import IsHr
from authenticate.utils import PHPJWTAuthentication
from employer.api.constants import EmployerType, ReserveStatus, EmployerStatus, PymentType
from employer.api.response import ApiResponse
from employer.api.serializer import DepartmentSerializer, GroupSerializer, EmployeePartialUpdateSerializer, \
    EmployeeListSerializer, EmployeeListSerializer2, EmlpyerSerializer
from employer.api.serializer.departments import DepartmentSerializer2
from employer.api.serializer.employee import EmployeeListSerializer5
from employer.models.models import Employees
from employer.models.models import Group, Departament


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
        try:
            branch_id = request.branch_id

            departments = self.get_queryset(branch_id)
            dep_data: tuple = DepartmentSerializer(departments, many=True).data,

            for datas in dep_data:
                for data in datas:
                    print(data)
                    dep_id = data['id']
                    count = Employees.objects.filter(department_id=dep_id).filter(
                        ~Q(status='kicked')).count()
                    data.update({'count': count})
            return ApiResponse.success(
                dep_data[0]
            )
        except Exception as e:
            raise ApiResponse.error(str(e))


class DepartmentView2(BaseEmployeeView):
    serializer_class = DepartmentSerializer
    permission_classes = [IsHr]
    authentication_classes = [PHPJWTAuthentication]

    def get_queryset(self, branch_id, *args, **kwargs):
        departments = Departament.objects.filter(branch_id=branch_id).all()
        return departments

    def get(self, request, *args, **kwargs):
        try:
            branch_id = request.branch_id

            departments = self.get_queryset(branch_id)
            dep_data = DepartmentSerializer2(departments, many=True).data,

            return ApiResponse.success(
                dep_data
            )
        except Exception as e:
            raise ApiResponse.error(str(e))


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
        is_ceo = request.user.role.name.lower() == 'ceo'

        # Raw SQL so'rovini try-except ichiga o'rash
        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    SELECT 
                        COALESCE(json_agg(
                            json_build_object(
                                'id', e.id,
                                'name', e.name,
                                'birthday',e.birthday,
                                'phone', e.phone,
                                'group', NULL,
                                'department', d.name,
                                'branch', b.name,
                                'group_id', e.group_id,
                                'department_id', e.department_id::text,
                                'user', CASE 
                                    WHEN u.id IS NULL THEN NULL 
                                    ELSE json_build_object(
                                        'username', u.username,
                                        'role', LOWER(COALESCE(r.name, '')),
                                        'role_id', COALESCE(r.id::text, ''),
                                        'description', r.description
                                    )
                                END,
                                'type', e.type,
                                'payment_type', e.payment_type,
                                'hiring_date', TO_CHAR(e.hiring_date, 'YYYY-MM-DD'),
                                'status', e.status,
                                'img', NULL,
                                'address', e.address,
                                'passport_number', e.passport_number,
                                'passport_code', e.passport_code,
                                'comment', e.comment
                            )
                        ), '[]')
                    FROM 
                        employees e
                    LEFT JOIN departments d ON e.department_id = d.id
                    LEFT JOIN branches b ON e.branch_id = b.id
                    LEFT JOIN user_user u ON e.user_id = u.id
                    LEFT JOIN user_role r ON u.role_id = r.id
                    WHERE 
                        e.branch_id = %s
                """, [branch_id])

                result = cursor.fetchone()[0]

                # Null holatini tekshirish
                if result is None:
                    result = []

                return ApiResponse.success(result)

        except (DatabaseError, Exception) as e:
            # Xatolik yuz berganda log yozish (optional)
            import logging
            logging.error(f"Raw SQL error: {str(e)}")

            # Xatolik yuz berganda oddiy Django ORM ga fallback qilish
            return self._original_get(request, branch_id, is_ceo)

    # Oddiy Django ORM bilan ma'lumotlarni olish (original method)
    def _original_get(self, request, branch_id, is_ceo):
        queryset = self.get_queryset(branch_id)

        # Select related va prefetch related qo'shamiz
        queryset = queryset.select_related(
            'user',
            'user__role',
            'department',
            'branch'
        ).prefetch_related(
            'simple_employees',
            'aup_employees',
            'reserve_employees'
        )

        # Kerak bo'lmagan maydonlarni yuklamaslik
        queryset = queryset.defer(
            'created_at',
            'updated_at'
        )

        # Serializer tanlash
        if is_ceo:
            serializer = EmployeeListSerializer2(queryset, many=True)
        else:
            serializer = EmployeeListSerializer5(queryset, many=True)

        return ApiResponse.success(serializer.data)

    # Fallback metod (agar raw SQL ishlamasa)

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
                            response_serializer = EmployeeListSerializer2(employee)
                        else:
                            response_serializer = EmployeeListSerializer(employee)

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
    permission_classes = [IsHr]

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
        if request.data is None:
            raise ApiResponse.error(
                {
                    'detail': 'Employee not found',
                }
            )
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
                        serializer = EmployeeListSerializer2(employee)
                    else:
                        serializer = EmployeeListSerializer(employee)
                    return ApiResponse.success(serializer.data)
            except Exception as e:
                return ApiResponse.error(
                    {'detail': str(e)},
                    status=status.HTTP_400_BAD_REQUEST
                )
        return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# For bulk operations if needed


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
