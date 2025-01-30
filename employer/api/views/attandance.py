from datetime import datetime, timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from employer.api.response import ApiResponse
from employer.api.serializer.employee import EmployeerSer
from employer.api.utilits.salary import AttendanceSalaryCalculator
from employer.api.validator.attance import AttendanceCreateValidator
from employer.api.views.views import BaseEmployeeView
from employer.models.models import Attendance, Employees


class AttendanceView(BaseEmployeeView):

    def get_attendance_object(self, attendance_id, branch_id):
        """Get attendance object with validation"""
        try:
            queryset = self.get_queryset(branch_id)
            return get_object_or_404(
                Attendance,
                employee__in=queryset.values_list('id', flat=True),
                id=attendance_id,
            )
        except Exception as e:
            return ApiResponse.error(
                {'detail': f'Davomat topilmadi: {str(e)}'},
                status=status.HTTP_404_NOT_FOUND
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


class AttendanceBulkCreateView(AttendanceView):
    def post(self, request):
        """Bir nechta davomat ma'lumotlarini yaratish."""
        try:
            attendance_data = request.data.get('attendance', [])

            # Validatsiyadan o'tkazish
            validator = AttendanceCreateValidator(attendance_data, request.branch_id)
            validator.validate()

            with transaction.atomic():
                attendances = []
                salary_calculations = []

                for item in attendance_data:
                    # Davomat yaratish
                    attendance = self._create_attendance(item, request.branch_id)
                    attendances.append(attendance)

                    # Agar check_out bo'lsa ish haqini hisoblash
                    if attendance.check_out and attendance.status != 'ABSENT':
                        salary_info = self._calculate_salary(attendance)
                        salary_calculations.append(salary_info)

                # Bulk create
                created = Attendance.objects.bulk_create(attendances)

                response_data = {
                    'detail': "Davomat ma'lumotlari muvaffaqiyatli saqlandi",
                    'count': len(created),
                }

                if salary_calculations:
                    response_data['salary_calculations'] = salary_calculations

                return ApiResponse.success(response_data)

        except ValidationError as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _create_attendance(self, item, branch_id):
        """Davomat yaratish va statusni aniqlash"""
        attendance = Attendance(
            employee_id=item['employee'],
            status=item['status'],
            date=timezone.now().date(),
            branch_id=branch_id,
            comment=item.get('comment')
        )

        if item['status'] != 'ABSENT':
            # Xodim ma'lumotlarini olish
            employee = Employees.objects.select_related('department').get(id=item['employee'])
            department = employee.department

            # Kirish vaqtini o'rnatish
            check_in_time = datetime.strptime(item['check_in'], '%H:%M').time()
            attendance.check_in = datetime.combine(timezone.now().date(), check_in_time)

            # Kechikishni tekshirish
            dept_start_time = department.start_time
            late_threshold = datetime.combine(
                timezone.now().date(),
                dept_start_time
            ) + timedelta(minutes=15)

            if check_in_time > late_threshold.time():
                attendance.status = 'LATE'

            # Chiqish vaqtini o'rnatish
            if item.get('check_out'):
                check_out_time = datetime.strptime(item['check_out'], '%H:%M').time()
                attendance.check_out = datetime.combine(
                    timezone.now().date(),
                    check_out_time
                )

                # Qo'shimcha ishlashni tekshirish
                if check_out_time > department.end_time:
                    attendance.status = 'OVERTIME'

        return attendance

    def _calculate_salary(self, attendance):
        """Ish haqi hisoblash"""
        calculator = AttendanceSalaryCalculator(attendance)
        salary_amount = calculator.calculate()

        return {
            'employee_id': attendance.employee_id,
            'status': attendance.status,
            'check_in': attendance.check_in.strftime('%H:%M'),
            'check_out': attendance.check_out.strftime('%H:%M') if attendance.check_out else None,
            'work_hours': float(attendance.work_hours),
            'overtime_hours': float(attendance.overtime_hours),
            'salary_amount': str(salary_amount) if salary_amount else None
        }
