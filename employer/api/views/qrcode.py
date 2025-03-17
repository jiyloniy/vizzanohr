from datetime import datetime, timedelta

from django.utils.timezone import make_naive, make_aware
from rest_framework.exceptions import ValidationError
from rest_framework.status import HTTP_500_INTERNAL_SERVER_ERROR, HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

from authenticate.roles import IsHr2
from employer.api.response import ApiResponse
from employer.api.serializer.attandance import AttendanceListSerializer
from employer.api.utilits.salary import AttendanceSalaryCalculator
from employer.api.validator.qrcodevalidator import AttendancePatchValidatorQrcode
from employer.api.views.attandance import AttendanceView
from employer.models.models import Attendance, Employees
from employer.models.salary import Salary


class AttendancePatchQrcode(AttendanceView):
    permission_classes = [IsHr2]

    def patch(self, request):
        """Davomat ma'lumotlarini yangilash"""
        try:
            print(request.data)

            employee_id = request.data.get('employee')
            if not employee_id:
                raise Exception('Employee ID is required')

            employee = Employees.objects.get(id=employee_id)
            if employee.status == 'kicked':
                raise Exception('Chopilgan xodim')
            if employee.department is None:
                raise Exception('Xodim hech qaysi bo\'limga biriktirilmagan')

            date = request.data.get('date')
            check_in_str = request.data.get('check_in')

            # Parse the check_in datetime string
            check_in = datetime.fromisoformat(check_in_str)
            print("check_in", check_in)
            # Make check_in timezone-aware if using Django timezone
            check_in = make_aware(check_in)

            # Convert date string to date object
            attendance_date = datetime.strptime(date, '%Y-%m-%d').date()

            dep_start_time = employee.department.start_time
            dep_end_time = employee.department.end_time

            # Combine date with department times
            combine_dep_start = datetime.combine(attendance_date, dep_start_time)
            combine_dep_end = datetime.combine(attendance_date, dep_end_time)
            print(combine_dep_end, "\n", combine_dep_start)
            # Make department times timezone-aware
            combine_dep_start = make_aware(combine_dep_start)
            combine_dep_end = make_aware(combine_dep_end)
            print(combine_dep_end, "\n", combine_dep_start)
            if combine_dep_start > check_in:
                check_in = combine_dep_start
            print("checkin", check_in, "\n")
            attendance = Attendance.objects.select_related(
                'employee',
                'employee__department'
            ).filter(
                employee=employee,
                date=attendance_date
            ).first()
            print(attendance)
            if check_in.time() > combine_dep_end.time():
                return ApiResponse.error(
                    'kirish vaqti chqish vaqtidan katta bo`lsihi mumkin emas'
                )
            if not attendance:
                attendance = Attendance.objects.create(
                    employee_id=employee.id,
                    date=attendance_date,
                    check_in=check_in,
                    check_out=combine_dep_end,
                    status='PRESENT',
                    work_hours=0,
                    overtime_hours=0
                )

            validator = AttendancePatchValidatorQrcode(request.data, attendance)
            validator.validate()

            # O'zgarishlarni saqlash
            old_work_hours = attendance.work_hours
            old_overtime_hours = attendance.overtime_hours

            check_in = request.data.get('check_in')
            check_out = request.data.get('check_out')
            status = request.data.get('status', attendance.status)
            if check_in:
                print('kirdi12')
                check_in = datetime.fromisoformat(check_in_str)
                print('kirdi12')
                print(combine_dep_start, check_in)
                check_in = make_aware(check_in)

                # Set default status as PRESENT
                status = 'PRESENT'

                # Check if check-in time is later than department start time
                if combine_dep_start > check_in:
                    print('kirdi12')
                    check_in = combine_dep_start
                else:
                    # Check if employee is late (more than 30 minutes)
                    late_threshold = combine_dep_start + timedelta(minutes=30)
                    if check_in > late_threshold:
                        status = 'LATE'
                if not attendance.check_out:
                    attendance.check_out = combine_dep_end
                if check_in > attendance.check_out:
                    return ApiResponse.error(
                        'Kirish vaqti chqish vaqtidan katta bo`lishi mumkin emas'
                    )
                # Apply the check-in time and status to attendance
                attendance.check_in = check_in
                attendance.status = status
                attendance.save()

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


        except Employees.DoesNotExist:
            return ApiResponse.error(
                {'detail': "Hodim  topilmadi"},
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
            print(attendance.check_in)
            print(attendance.check_out)
            print(dept_end)
            checkout = make_naive(attendance.check_out) if attendance.check_out.tzinfo else attendance.check_out
            if checkout > dept_end:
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
                checkout = make_naive(attendance.check_out) if attendance.check_out.tzinfo else attendance.check_out

                # Calculate total time between check_in and check_out
                regular_hours = (checkout - check_intime).total_seconds() / 3600
                regular_hours = convert_to_hours_minutes(regular_hours)

                print(f"Асосий вақт: {format_hours_minutes(regular_hours)}")

            # Set status
            late_threshold = dept_start + timedelta(minutes=30)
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
