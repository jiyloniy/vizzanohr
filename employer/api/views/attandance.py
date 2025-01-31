from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.status import HTTP_500_INTERNAL_SERVER_ERROR, HTTP_400_BAD_REQUEST

from employer.api.response import ApiResponse
from employer.api.serializer.attandance import AttendanceListSerializer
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


class DepartmentVew2(BaseEmployeeView):
    def get(self, request, pk):
        try:
            branch_id = request.branch_id
            employers = Employees.objects.filter(branch_id=branch_id, department_id=pk).filter(
                ~Q(status='kicked')).all()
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

    def get(self, request):
        """Davomat ma'lumotlarini olish"""
        try:
            # Filterlar
            branch_id = request.branch_id
            date = request.GET.get('date')  # YYYY-MM-DD
            department_id = request.GET.get('department_id')
            status = request.GET.get('status')
            employee_id = request.GET.get('employee')

            # Asosiy queryset
            queryset = Attendance.objects.filter(employee__branch_id=branch_id).select_related(
                'employee',
                'employee__user',
                'employee__department'
            )

            # Filtrlash

            if department_id:
                queryset = queryset.filter(employee__department_id=department_id)
            if date:
                try:
                    search_date = datetime.strptime(date, '%Y-%m-%d').date()
                    queryset = queryset.filter(date=search_date)
                except ValueError:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri sana formati. Format: YYYY-MM-DD"},
                        status=HTTP_400_BAD_REQUEST
                    )
            if status:
                if status not in dict(Attendance.ATTENDANCE_STATUS):
                    return ApiResponse.error(
                        {
                            "detail": "Noto'g'ri status",
                            "allowed_statuses": dict(Attendance.ATTENDANCE_STATUS)
                        },
                        status=HTTP_400_BAD_REQUEST
                    )
                queryset = queryset.filter(status=status)

            if employee_id:
                queryset = queryset.filter(employee_id=employee_id)

            # Serializatsiya
            serializer = AttendanceListSerializer(queryset, many=True)

            # Statistika
            stats = {
                'total': queryset.count(),
                'present': queryset.filter(status='PRESENT').count(),
                'absent': queryset.filter(status='ABSENT').count(),
                'late': queryset.filter(status='LATE').count(),
                'overtime': queryset.filter(status='OVERTIME').count(),
                'total_work_hours': sum(float(a.work_hours) for a in queryset),
                'total_overtime_hours': sum(float(a.overtime_hours) for a in queryset)
            }

            return ApiResponse.success({
                'attendances': serializer.data,
                'statistics': stats,
                'filters': {
                    'date': date,
                    'department_id': department_id,
                    'status': status,
                    'employee_id': employee_id
                }
            })

        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=HTTP_500_INTERNAL_SERVER_ERROR
            )

    def post(self, request):
        print(request.data)
        """Bir nechta davomat ma'lumotlarini yaratish."""
        try:
            attendance_data = request.data.get('attendance', [])

            # Validatsiyadan o'tkazish
            validator = AttendanceCreateValidator(request.data, request.branch_id)
            validator.validate()

            with transaction.atomic():
                attendances = []
                salary_calculations = []

                for item in attendance_data:
                    # Davomat yaratish
                    attendance = self._create_attendance(item, request.branch_id)
                    attendances.append(attendance)

                    # Agar check_out bo'lsa ish haqini hisoblash
                    if attendance.check_out and attendance.status != 'ABSENT' and attendance.employee.type == 'aup':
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
            date=item['date'],
            comment=item.get('comment')
        )

        if item['status'] != 'ABSENT':
            # Xodim ma'lumotlarini olish
            employee = Employees.objects.select_related('department').get(id=item['employee'])
            department = employee.department

            # Parse ISO format datetime string
            check_in_dt = datetime.strptime(item['check_in'], '%Y-%m-%dT%H:%M:%S.%f')
            attendance.check_in = check_in_dt

            # Kechikishni tekshirish
            dept_start_time = department.start_time
            late_threshold = datetime.combine(
                check_in_dt.date(),
                dept_start_time
            ) + timedelta(minutes=15)

            if check_in_dt.time() > late_threshold.time():
                attendance.status = 'LATE'

            # Chiqish vaqtini o'rnatish
            if item.get('check_out'):
                check_out_dt = datetime.strptime(item['check_out'], '%Y-%m-%dT%H:%M:%S.%f')
                attendance.check_out = check_out_dt

                # Qo'shimcha ishlashni tekshirish
                if check_out_dt.time() > department.end_time:
                    attendance.status = 'OVERTIME'

                # Calculate work hours and overtime hours
                work_duration = check_out_dt - check_in_dt
                total_hours = work_duration.total_seconds() / 3600  # Convert to hours

                # Calculate regular work hours and overtime
                regular_end_time = datetime.combine(check_in_dt.date(), department.end_time)
                if check_out_dt > regular_end_time:
                    regular_duration = regular_end_time - check_in_dt
                    overtime_duration = check_out_dt - regular_end_time
                    attendance.work_hours = regular_duration.total_seconds() / 3600
                    attendance.overtime_hours = overtime_duration.total_seconds() / 3600
                else:
                    attendance.work_hours = total_hours
                    attendance.overtime_hours = 0

        return attendance

    def _calculate_salary(self, attendance):
        """Ish haqi hisoblash"""
        calculator = AttendanceSalaryCalculator(attendance)
        salary_amount = calculator.calculate()

        response_data = {
            'employee_id': attendance.employee_id,
            'status': attendance.status,
            'check_in': attendance.check_in.strftime('%Y-%m-%dT%H:%M:%S.%f') if attendance.check_in else None,
            'check_out': attendance.check_out.strftime('%Y-%m-%dT%H:%M:%S.%f') if attendance.check_out else None,
            'work_hours': float(attendance.work_hours),
            'overtime_hours': float(attendance.overtime_hours),
            # 'salary_amount': str(salary_amount) if salary_amount else None
        }

        return response_data
