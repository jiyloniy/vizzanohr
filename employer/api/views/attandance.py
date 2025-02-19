from datetime import datetime, timedelta

import pytz
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.timezone import make_naive, make_aware
from rest_framework import status
from rest_framework.exceptions import ValidationError, PermissionDenied
from rest_framework.status import HTTP_500_INTERNAL_SERVER_ERROR, HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

from authenticate.roles import IsHr2
from employer.api.response import ApiResponse
from employer.api.serializer.attandance import AttendanceListSerializer
from employer.api.serializer.employee import EmployeerSer
from employer.api.utilits.salary import AttendanceSalaryCalculator
from employer.api.validator.attance import AttendanceCreateValidator, AttendancePatchValidator
from employer.api.views.views import BaseEmployeeView
from employer.models.models import Attendance, Employees
from employer.models.salary import Salary


class AttendanceView(BaseEmployeeView):
    permission_classes = [IsHr2]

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
            # Filterlar - default qiymatlar bilan
            branch_id = request.branch_id
            date = request.GET.get('date', '')  # YYYY-MM-DD
            department_id = request.GET.get('department_id', '')
            status = request.GET.get('status', '')
            employee_id = request.GET.get('employee', '')

            if not branch_id:
                return ApiResponse.error(
                    {"detail": "Branch ID topilmadi"},
                    status=HTTP_400_BAD_REQUEST
                )

            # Asosiy queryset
            try:
                queryset = Attendance.objects.filter(
                    employee__branch_id=branch_id
                ).select_related(
                    'employee',
                    'employee__user',
                    'employee__department'
                )
            except Exception as query_error:
                return ApiResponse.error(
                    {"detail": f"Ma'lumotlarni olishda xatolik: {str(query_error)}"},
                    status=HTTP_500_INTERNAL_SERVER_ERROR
                )

            # Filtrlash
            if department_id:
                try:
                    department_id = int(department_id)
                    queryset = queryset.filter(employee__department_id=department_id)
                except ValueError:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri department ID formati"},
                        status=HTTP_400_BAD_REQUEST
                    )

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
                allowed_statuses = dict(Attendance.ATTENDANCE_STATUS)
                if status not in allowed_statuses:
                    return ApiResponse.error(
                        {
                            "detail": "Noto'g'ri status",
                            "allowed_statuses": allowed_statuses
                        },
                        status=HTTP_400_BAD_REQUEST
                    )
                queryset = queryset.filter(status=status)

            if employee_id:
                try:
                    employee_id = int(employee_id)
                    queryset = queryset.filter(employee_id=employee_id)
                except ValueError:
                    return ApiResponse.error(
                        {"detail": "Noto'g'ri employee ID formati"},
                        status=HTTP_400_BAD_REQUEST
                    )

            # Serializatsiya
            try:
                serializer = AttendanceListSerializer(queryset, many=True)
            except Exception as ser_error:
                return ApiResponse.error(
                    {"detail": f"Serializatsiya xatosi: {str(ser_error)}"},
                    status=HTTP_500_INTERNAL_SERVER_ERROR
                )

            # Statistika - xavfsiz hisoblash
            try:
                total_work_hours = sum(
                    float(a.work_hours or 0)
                    for a in queryset
                    if hasattr(a, 'work_hours')
                )
                total_overtime_hours = sum(
                    float(a.overtime_hours or 0)
                    for a in queryset
                    if hasattr(a, 'overtime_hours')
                )

                stats = {
                    'total': queryset.count() or 0,
                    'present': queryset.filter(status='PRESENT').count() or 0,
                    'absent': queryset.filter(status='ABSENT').count() or 0,
                    'late': queryset.filter(status='LATE').count() or 0,
                    'overtime': queryset.filter(status='OVERTIME').count() or 0,
                    'total_work_hours': float(total_work_hours),
                    'total_overtime_hours': float(total_overtime_hours)
                }
            except Exception as stats_error:
                stats = {
                    'total': 0,
                    'present': 0,
                    'absent': 0,
                    'late': 0,
                    'overtime': 0,
                    'total_work_hours': 0.0,
                    'total_overtime_hours': 0.0
                }

            response_data = {
                'attendances': serializer.data,
                'statistics': stats,
                'filters': {
                    'date': date or None,
                    'department_id': department_id or None,
                    'status': status or None,
                    'employee_id': employee_id or None
                }
            }

            return ApiResponse.success(response_data)

        except Exception as e:
            return ApiResponse.error(
                {'detail': f"Tizim xatosi: {str(e)}"},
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
                    if attendance.employee.status != 'kicked':
                        if attendance.check_out and attendance.status != 'ABSENT':

                            if attendance.employee.payment_type == 'hourly' or attendance.employee.status == 'reserv':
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

        def convert_to_hours_minutes(hours):
            """Soatlarni hours.minutes formatiga o'tkazish"""
            total_minutes = int(hours * 60)
            hours = total_minutes // 60
            minutes = total_minutes % 60
            return float(f"{hours}.{minutes:02d}")  # 9 soat 19 minut = 9.19

        attendance = Attendance(
            employee_id=item['employee'],
            status=item['status'],
            date=item['date'],
            comment=item.get('comment'),
            work_hours=0,
            overtime_hours=0
        )

        if item['status'] != 'ABSENT':
            # Employee va department ma'lumotlarini olish
            employee = Employees.objects.select_related('department').get(id=item['employee'])
            department = employee.department

            # Kelish vaqtini olish va o'rnatish
            check_in_dt = datetime.strptime(item['check_in'], '%Y-%m-%dT%H:%M:%S.%f')
            attendance.check_in = check_in_dt

            # Bo'lim vaqtlarini olish
            dept_start = datetime.combine(check_in_dt.date(), department.start_time)
            dept_end = datetime.combine(check_in_dt.date(), department.end_time)

            # Kechikishni tekshirish
            late_threshold = dept_start + timedelta(minutes=30)
            if check_in_dt > late_threshold:
                attendance.status = 'LATE'

            # Ketish vaqtini qayta ishlash
            if item.get('check_out'):
                check_out_dt = datetime.strptime(item['check_out'], '%Y-%m-%dT%H:%M:%S.%f')
                attendance.check_out = check_out_dt

                # Ish soatlarini hisoblash
                total_duration = (check_out_dt - check_in_dt).total_seconds() / 3600

                # Agar ketish vaqti bo'lim yakunidan keyin bo'lsa
                if check_out_dt > dept_end:
                    if check_in_dt <= dept_end:
                        # Regular hours - check_in dan dept_end gacha
                        regular_hours = (dept_end - check_in_dt).total_seconds() / 3600
                        # Overtime - dept_end dan check_out gacha
                        overtime_hours = (check_out_dt - dept_end).total_seconds() / 3600

                        # Soat.minut formatiga o'tkazish
                        regular_hours = convert_to_hours_minutes(regular_hours)
                        overtime_hours = convert_to_hours_minutes(overtime_hours)

                        # print(f"Асосий соатлар: {regular_hours}")  # Masalan: 9.19
                        # print(f"Қўшимча соатлар: {overtime_hours}")  # Masalan: 2.30
                    else:
                        # Agar check_in ham bo'lim yakunidan keyin bo'lsa, hammasi overtime
                        regular_hours = 0
                        overtime_hours = convert_to_hours_minutes(total_duration)

                    attendance.work_hours = regular_hours  # Endi format: 9.19 (9 soat 19 minut)
                    attendance.overtime_hours = overtime_hours
                    attendance.status = 'OVERTIME'
                else:
                    # Normal ish kuni - hamma soatlar regular
                    attendance.work_hours = convert_to_hours_minutes(total_duration)
                    attendance.overtime_hours = 0

        return attendance

    def _calculate_salary(self, attendance):
        """Ish haqi hisoblash"""
        calculator = AttendanceSalaryCalculator(attendance)
        calculator.calculate()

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


class AttendancePatch(AttendanceView):
    permission_classes = [IsHr2]

    def patch(self, request, pk):
        """Davomat ma'lumotlarini yangilash"""
        try:
            attendance = Attendance.objects.select_related(
                'employee',
                'employee__department'
            ).get(id=pk, employee__branch_id=request.branch_id)

            # Validatsiya
            today = datetime.today()
            # agar userni role superhr,or hr bulsa faqat bugungi tahrirlash mumkinn holos

            validator = AttendancePatchValidator(request.data, attendance)
            validator.validate()

            # O'zgarishlarni saqlash
            old_status = attendance.status
            old_work_hours = attendance.work_hours
            old_overtime_hours = attendance.overtime_hours

            status = request.data.get('status', attendance.status)
            check_in = request.data.get('check_in')
            check_out = request.data.get('check_out')

            if check_in:
                attendance.check_in = datetime.strptime(check_in, '%Y-%m-%dT%H:%M:%S.%f')
            if check_out:
                attendance.check_out = datetime.strptime(check_out, '%Y-%m-%dT%H:%M:%S.%f')
            print(attendance.check_in)

            print(attendance.check_out)
            comment = request.data.get('comment')
            if comment:
                attendance.comment = comment
                # Status o'zgarishi
            if status:
                attendance.status = status

                # Agar ABSENT ga o'zgarsa
            if status == 'ABSENT':
                attendance.check_in = None
                attendance.check_out = None
                attendance.work_hours = 0
                attendance.overtime_hours = 0

                # Oylikni o'chirish
                Salary.objects.filter(
                    employee=attendance.employee,
                    date=attendance.date
                ).delete()

            # Agar ABSENT dan boshqa statusga o'zgarsa
            # elif old_status == 'ABSENT' and attendance.check_in:
            #     # Yangi holatga qarab ish soatlarini hisoblash
            #     self._calculate_work_hours(attendance)

            # Vaqt o'zgarishi
            attendance.save()
            if status != 'ABSENT':
                if check_in or check_out:
                    self._calculate_work_hours(attendance)

            # O'zgarishlarni saqlash
            attendance.save()

            # Agar ish soatlari o'zgargan bo'lsa oylikni qayta hisoblash
            if (old_work_hours != attendance.work_hours or
                    old_overtime_hours != attendance.overtime_hours):
                if attendance.status != 'ABSENT':
                    if attendance.employee.status != 'kicked':
                        if attendance.check_out:
                            if attendance.employee.payment_type == 'hourly' or attendance.employee.status == 'reserv':
                                calculator = AttendanceSalaryCalculator(attendance)
                                calculator.calculate()

            return ApiResponse.success({
                'detail': "Davomat muvaffaqiyatli yangilandi",
                'attendance': AttendanceListSerializer(attendance).data
            })

        except Attendance.DoesNotExist:
            return ApiResponse.error(
                {'detail': "Davomat topilmadi"},
                status=HTTP_404_NOT_FOUND
            )
        except ValidationError as e:
            return ApiResponse.error(str(e), status=HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(
                {'detail': str(e)},
                status=HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _calculate_work_hours(self, attendance):
        """
        Calculates working hours and overtime, storing as hours.minutes format
        """
        try:
            if not attendance.check_in or not attendance.check_out:
                attendance.work_hours = 0
                attendance.overtime_hours = 0
                return False

            employee = attendance.employee
            department = employee.department

            # Get department schedule times
            check_in_date = attendance.check_in.date()
            dept_start = datetime.combine(check_in_date, department.start_time)
            dept_end = datetime.combine(check_in_date, department.end_time)
            print(attendance.check_in)
            print(attendance.check_out)
            print(f"\nДепартамент вақти: {department.start_time} - {department.end_time}")
            print(f"Ҳақиқий вақт: {attendance.check_in.time()} - {attendance.check_out.time()}")

            def convert_to_hours_minutes(hours):
                """Convert decimal hours to hours.minutes format"""
                total_minutes = int(hours * 60)
                hours = total_minutes // 60
                minutes = total_minutes % 60
                return float(f"{hours}.{minutes:02d}")  # Returns like 9.19 for 9 hours 19 minutes

            def format_hours_minutes(hours_minutes):
                """Format hours.minutes to display string"""
                hours = int(hours_minutes)
                minutes = int((hours_minutes % 1) * 100)
                return f"{hours} соат {minutes} минут"

            # Initialize hours
            regular_hours = 0
            overtime_hours = 0

            # Case 1: If checked out after department end
            # print(attendance.check_in)
            # print(attendance.check_out)
            # print(dept_end)
            if attendance.check_out > dept_end:
                # print('kirdi 1')
                # print(dept_end)
                # print( make_naive(
                #     attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in )
                # print(attendance.check_out)
                check_intime = make_naive(
                    attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in
                if check_intime <= dept_end:
                    # print('kirdi 2')
                    # Regular hours from check_in to dept_end
                    check_intime = make_naive(
                        attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in
                    regular_hours = (dept_end - check_intime).total_seconds() / 3600
                    # Overtime from dept_end to check_out
                    # print("kirdi 3")
                    overtime_hours = (attendance.check_out - dept_end).total_seconds() / 3600
                    # print(regular_hours)
                    # print(overtime_hours)
                    regular_hours = convert_to_hours_minutes(regular_hours)
                    overtime_hours = convert_to_hours_minutes(overtime_hours)
                    # print(f"Асосий вақт: {format_hours_minutes(regular_hours)}")
                    # print(f"Қўшимча вақт: {format_hours_minutes(overtime_hours)}")
                else:
                    check_intime = make_naive(
                        attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in
                    # All hours are overtime if started after department end
                    overtime_hours = (attendance.check_out - check_intime).total_seconds() / 3600
                    overtime_hours = convert_to_hours_minutes(overtime_hours)
                    # print(f"Қўшимча вақт: {format_hours_minutes(overtime_hours)}")
            else:
                check_intime = make_naive(attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in
                # Calculate total time between check_in and check_out
                regular_hours = (attendance.check_out - check_intime).total_seconds() / 3600
                regular_hours = convert_to_hours_minutes(regular_hours)
                # print(f"Асосий вақт: {format_hours_minutes(regular_hours)}")

            # Set status
            late_threshold = dept_start + timedelta(minutes=15)
            check_intime = make_naive(attendance.check_in) if attendance.check_in.tzinfo else attendance.check_in
            if check_intime > dept_end:
                attendance.status = 'OVERTIME'
            elif check_intime > late_threshold:
                attendance.status = 'LATE'
            elif overtime_hours > 0:
                attendance.status = 'OVERTIME'
            else:
                attendance.status = 'PRESENT'

            # Store values in hours.minutes format
            attendance.work_hours = regular_hours  # Will be stored as 9.19 for 9 hours 19 minutes
            attendance.overtime_hours = overtime_hours

            # print(f"\nЯкуний ҳисоб:")
            # print(f"Асосий вақт: {format_hours_minutes(attendance.work_hours)}")
            # print(f"Қўшимча вақт: {format_hours_minutes(attendance.overtime_hours)}")
            # print(f"Статус: {attendance.status}")
            # print(f"Database форматида: {attendance.work_hours} ва {attendance.overtime_hours}")

            return True

        except Exception as e:
            # print(f"Хатолик юз берди: {str(e)}")
            # attendance.work_hours = 0
            # attendance.overtime_hours = 0

            raise ApiResponse.error(str(e), status=HTTP_400_BAD_REQUEST)
