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


class DepartamenVew2(BaseEmployeeView):
    def get(self, request, pk):
        try:
            branch_id = request.branch_id
            employers = Employees.objects.filter(branch_id=branch_id, status='working', department_id=pk)
            data = EmployeerSer(employers, many=True).data

            return ApiResponse.success(
                data,
                status=status.HTTP_200_OK
            )
        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
            )
