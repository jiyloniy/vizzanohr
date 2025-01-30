from django.db.transaction import atomic
from django.shortcuts import get_object_or_404
from rest_framework import status

from employer.api.response import ApiResponse
from employer.api.serializer.attandance import AttendanceSerializer
from employer.api.serializer.employee import EmployeerSer
from employer.api.views.views import BaseEmployeeView
from employer.models.models import Attendance, Employees


class AttendanceView(BaseEmployeeView):
    serializer_class = AttendanceSerializer

    def get_attendance_object(self, attendance_id, branch_id):
        """Get attendance object with validation"""
        try:
            queryset = self.get_queryset(branch_id)
            return get_object_or_404(
                Attendance.objects.filter(employee__in=queryset),
                id=attendance_id
            )
        except Exception as e:
            return ApiResponse.error(
                {'detail': f'Davomat topilmadi: {str(e)}'},
                status=status.HTTP_404_NOT_FOUND
            )

    def get(self, request, attendance_id=None):
        """
        GET /api/attendance/ - Barcha davomatlar ro'yxati
        GET /api/attendance/{id}/ - Bitta davomat ma'lumoti
        """
        try:
            branch_id = request.user.employee.branch.id

            if attendance_id:
                attendance = self.get_attendance_object(attendance_id, branch_id)
                serializer = self.serializer_class(attendance)
                return ApiResponse.success(serializer.data)

            queryset = self.get_queryset(branch_id)
            attendances = Attendance.objects.filter(employee__in=queryset)

            # Filtering
            employee_id = request.query_params.get('employee')
            date_from = request.query_params.get('date_from')
            date_to = request.query_params.get('date_to')
            status_param = request.query_params.get('status')

            if employee_id:
                attendances = attendances.filter(employee_id=employee_id)
            if date_from:
                attendances = attendances.filter(date__gte=date_from)
            if date_to:
                attendances = attendances.filter(date__lte=date_to)
            if status_param:
                attendances = attendances.filter(status=status_param)

            serializer = self.serializer_class(attendances, many=True)
            return ApiResponse.success(serializer.data)

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def post(self, request):
        """
        POST /api/attendance/ - Yangi davomat yaratish
        """
        try:
            with atomic():
                branch_id = request.user.employee.branch.id
                employees = self.get_queryset(branch_id)

                # Check if employee belongs to branch
                employee_id = request.data.get('employee')
                if not employees.filter(id=employee_id).exists():
                    return ApiResponse.error(
                        {'detail': "Bu xodim sizning filialingizga tegishli emas"},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                serializer = self.serializer_class(data=request.data)
                serializer.is_valid(raise_exception=True)
                attendance = serializer.save()

                return ApiResponse.success(
                    self.serializer_class(attendance).data,
                    status=status.HTTP_201_CREATED
                )

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def put(self, request, attendance_id):
        """
        PUT /api/attendance/{id}/ - Davomatni yangilash
        """
        try:
            with atomic():
                branch_id = request.user.employee.branch.id
                attendance = self.get_attendance_object(attendance_id, branch_id)

                serializer = self.serializer_class(
                    attendance,
                    data=request.data,
                    partial=False
                )
                serializer.is_valid(raise_exception=True)
                updated_attendance = serializer.save()

                return ApiResponse.success(
                    self.serializer_class(updated_attendance).data
                )

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def patch(self, request, attendance_id):
        """
        PATCH /api/attendance/{id}/ - Davomatni qisman yangilash
        """
        try:
            with atomic():
                branch_id = request.user.employee.branch.id
                attendance = self.get_attendance_object(attendance_id, branch_id)

                serializer = self.serializer_class(
                    attendance,
                    data=request.data,
                    partial=True
                )
                serializer.is_valid(raise_exception=True)
                updated_attendance = serializer.save()

                return ApiResponse.success(
                    self.serializer_class(updated_attendance).data
                )

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )

    def delete(self, request, attendance_id):
        """
        DELETE /api/attendance/{id}/ - Davomatni o'chirish
        """
        try:
            with atomic():
                branch_id = request.user.employee.branch.id
                attendance = self.get_attendance_object(attendance_id, branch_id)
                attendance.delete()

                return ApiResponse.success(
                    {'detail': "Davomat muvaffaqiyatli o'chirildi"},
                    status=status.HTTP_204_NO_CONTENT
                )

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class AttendanceBulkCreateView(BaseEmployeeView):
    serializer_class = AttendanceSerializer

    def post(self, request):
        """
        POST /api/attendance/bulk/ - Ko'p sonli davomatlarni bir vaqtda yaratish

        Request body format:
        {
            "attendances": [
                {
                    "employee": 1,
                    "check_in": "2024-01-15T09:00:00",
                    "check_out": "2024-01-15T18:00:00",
                    "comment": "Normal ish kuni"
                },
                ...
            ]
        }
        """
        try:
            with atomic():
                branch_id = request.user.employee.branch.id
                employees = self.get_queryset(branch_id)

                # Request dan davomatlar ro'yxatini olish
                attendance_data = request.data.get('attendances', [])

                if not attendance_data:
                    return ApiResponse.error(
                        {'detail': "Davomat ma'lumotlari topilmadi"},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Xodimlarni tekshirish
                employee_ids = [data.get('employee') for data in attendance_data]
                valid_employees = set(employees.values_list('id', flat=True))
                invalid_employees = set(employee_ids) - valid_employees

                if invalid_employees:
                    return ApiResponse.error(
                        {
                            'detail': "Ba'zi xodimlar sizning filialingizga tegishli emas",
                            'invalid_employee_ids': list(invalid_employees)
                        },
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Har bir davomatni validatsiya qilish va saqlash
                created_attendances = []
                errors = []

                for index, data in enumerate(attendance_data):
                    try:
                        serializer = self.serializer_class(data=data)
                        serializer.is_valid(raise_exception=True)
                        attendance = serializer.save()
                        created_attendances.append(attendance)
                    except Exception as e:
                        errors.append({
                            'index': index,
                            'employee_id': data.get('employee'),
                            'error': str(e)
                        })

                # Statistika tayyorlash
                response_stats = {
                    'total_submitted': len(attendance_data),
                    'successfully_created': len(created_attendances),
                    'failed': len(errors),
                    'status_distribution': {}
                }

                # Status bo'yicha statistika
                for attendance in created_attendances:
                    status_name = attendance.status
                    response_stats['status_distribution'][status_name] = \
                        response_stats['status_distribution'].get(status_name, 0) + 1

                response_data = {
                    'attendances': self.serializer_class(
                        created_attendances,
                        many=True
                    ).data,
                    'statistics': response_stats
                }

                if errors:
                    response_data['errors'] = errors
                    return ApiResponse.success(
                        response_data,
                        status=status.HTTP_207_MULTI_STATUS
                    )

                return ApiResponse.success(
                    response_data,
                    status=status.HTTP_201_CREATED
                )

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class DepartamenVew(BaseEmployeeView):
    def get(self, request, pk):
        try:
            branch_id = request.branch_id
            employers = Employees.objects.filter(branch_id=branch_id)
            department_employers = employers.filter(department_id=pk)
            data = EmployeerSer(department_employers, many=True).data
            return ApiResponse.success(
                data,
                status=status.HTTP_200_OK
            )
        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
            )
