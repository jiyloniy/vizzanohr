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
        """Bir nechta davomat ma'lumotlarini yaratish."""
        try:
            attendance_data = request.data.get('attendance', [])

            # Validatsiyadan o'tkazish
            validator = AttendanceCreateValidator(request.data, request.branch_id)
            validator.validate()

            created_attendances = []
            salary_calculations = []

            with transaction.atomic():
                for item in attendance_data:
                    # Check if attendance already exists for this employee and date
                    existing_attendance = Attendance.objects.filter(
                        employee_id=item['employee'],
                        date=item['date']
                    ).first()

                    if existing_attendance:
                        return ApiResponse.error(
                            {'detail': f"Attendance already exists for employee {item['employee']} on {item['date']}"},
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    # Davomat yaratish
                    attendance = self._create_attendance(item, request.branch_id)

                    # Har bir attendance ni alohida saqlash
                    attendance.save()
                    created_attendances.append(attendance)

                    # Agar check_out bo'lsa ish haqini hisoblash
                    if attendance.check_out and attendance.status != 'ABSENT' and attendance.employee.type == 'aup':
                        salary_info = self._calculate_salary(attendance)
                        salary_calculations.append(salary_info)

                response_data = {
                    'detail': "Davomat ma'lumotlari muvaffaqiyatli saqlandi",
                    'count': len(created_attendances),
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
            comment=item.get('comment'),
            work_hours=0,
            overtime_hours=0
        )

        if item['status'] != 'ABSENT':
            # Get employee and department info
            employee = Employees.objects.select_related('department').get(id=item['employee'])
            department = employee.department

            # Parse check-in time
            check_in_dt = datetime.strptime(item['check_in'], '%Y-%m-%dT%H:%M:%S.%f')
            attendance.check_in = check_in_dt

            # Get department start time
            dept_start = datetime.combine(check_in_dt.date(), department.start_time)

            # Check for late arrival
            late_threshold = dept_start + timedelta(minutes=15)
            if check_in_dt > late_threshold:
                attendance.status = 'LATE'

            # Process check-out if exists
            if item.get('check_out'):
                check_out_dt = datetime.strptime(item['check_out'], '%Y-%m-%dT%H:%M:%S.%f')
                attendance.check_out = check_out_dt
                print(check_out_dt)
                # Get department end time
                dept_end = datetime.combine(check_in_dt.date(), department.end_time)
                print('dept_end', dept_end)
                # Oddiy usulda vaqtlarni hisoblash
                if check_out_dt > dept_end:
                    # Overtime holatida
                    attendance.status = 'OVERTIME'

                    # work_hours = dept_end gacha bo'lgan vaqt
                    work_duration = dept_end - check_in_dt
                    print('work_duration', work_duration)
                    attendance.work_hours = work_duration.total_seconds() / 3600

                    # overtime_hours = dept_end dan keyingi vaqt
                    overtime_duration = check_out_dt - dept_end
                    print('overtime_duration', overtime_duration)
                    attendance.overtime_hours = overtime_duration.total_seconds() / 3600
                else:
                    # Normal holatda
                    work_duration = check_out_dt - check_in_dt
                    attendance.work_hours = work_duration.total_seconds() / 3600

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
