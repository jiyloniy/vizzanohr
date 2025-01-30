from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.utils import timezone

from employer.models.models import Attendance, Employees


class AttendanceCreateValidator:
    """Davomat yaratish uchun validatsiya klassi."""

    ATTENDANCE_STATUS = {
        'PRESENT': 'Keldi',
        'ABSENT': 'Kelmadi',
        'LATE': 'Kechikdi',
        'OVERTIME': "Qo'shimcha ishladi"
    }

    def __init__(self, data, branch_id):
        self.data = data if isinstance(data, list) else [data]
        self.branch_id = branch_id
        self.employee_ids = [item.get('employee') for item in self.data]
        self.today = timezone.now().date()

    def validate(self):
        """Barcha validatsiyalarni ketma-ket ishga tushirish"""
        self._validate_base_data()
        self._validate_employees()
        self._validate_attendance_rules()
        self._validate_time_rules()
        # self._validate_salary_rules()
        return True

    def _validate_base_data(self):
        """Asosiy ma'lumotlarni tekshirish"""
        if not self.data:
            raise ValidationError({
                'detail': "Davomat ma'lumotlari topilmadi"
            })

        for item in self.data:
            if not item.get('employee'):
                raise ValidationError({
                    'detail': "Xodim ID si ko'rsatilmagan"
                })

            if not item.get('status'):
                raise ValidationError({
                    'detail': "Davomat statusi ko'rsatilmagan",
                    'employee': item.get('employee')
                })

            if item['status'] not in self.ATTENDANCE_STATUS:
                raise ValidationError({
                    'detail': "Noto'g'ri davomat statusi",
                    'status': item['status'],
                    'allowed_statuses': list(self.ATTENDANCE_STATUS.keys())
                })

            # Kelgan xodim uchun check_in majburiy
            if item['status'] != 'ABSENT' and not item.get('check_in'):
                raise ValidationError({
                    'detail': "Kirish vaqti ko'rsatilmagan",
                    'employee': item.get('employee')
                })

            # Kelmagan xodim uchun sabab majburiy
            if item['status'] == 'ABSENT' and not item.get('comment'):
                raise ValidationError({
                    'detail': "Kelmagan xodim uchun sabab ko'rsatilmagan",
                    'employee': item.get('employee')
                })

    def _validate_employees(self):
        """Xodimlar ma'lumotlarini tekshirish"""
        employees = Employees.objects.filter(
            id__in=self.employee_ids,
            branch_id=self.branch_id
        )

        if not employees:
            raise ValidationError({
                'detail': "Xodimlar topilmadi"
            })

        existing_ids = {emp.id for emp in employees}
        non_existing = set(self.employee_ids) - existing_ids

        if non_existing:
            raise ValidationError({
                'detail': "Quyidagi xodimlar topilmadi",
                'employee_ids': list(non_existing)
            })

        # Ishdan ketgan xodimlarni tekshirish
        kicked_employees = [
            emp.id for emp in employees
            if emp.status == 'kicked'
        ]

        if kicked_employees:
            raise ValidationError({
                'detail': "Quyidagi xodimlar ishdan ketgan",
                'employee_ids': kicked_employees
            })

        # Bo'limga biriktirilganligini tekshirish
        no_department = [
            emp.id for emp in employees
            if not emp.department
        ]

        if no_department:
            raise ValidationError({
                'detail': "Quyidagi xodimlar bo'limga biriktirilmagan",
                'employee_ids': no_department
            })

        # Bugungi davomati mavjud xodimlarni tekshirish
        already_attended = Attendance.objects.filter(
            employee_id__in=self.employee_ids,
            date=self.today
        ).values_list('employee_id', flat=True)

        if already_attended:
            raise ValidationError({
                'detail': "Quyidagi xodimlar uchun bugungi davomat mavjud",
                'employee_ids': list(already_attended)
            })

        self.employees = {emp.id: emp for emp in employees}

    def _validate_attendance_rules(self):
        """Davomat qoidalarini tekshirish"""
        for item in self.data:
            employee = self.employees[item['employee']]
            status = item['status']

            # Kelmagan xodimlar uchun
            if status == 'ABSENT':
                if item.get('check_in') or item.get('check_out'):
                    raise ValidationError({
                        'detail': "Kelmagan xodim uchun kirish/chiqish vaqti bo'lmasligi kerak",
                        'employee': employee.id
                    })

            # Kelgan xodimlar uchun
            else:
                check_in = item.get('check_in')
                check_out = item.get('check_out')

                try:
                    check_in_time = datetime.strptime(check_in, '%H:%M').time()
                    department = employee.department

                    # Bo'lim ish vaqtiga mosligini tekshirish
                    if check_in_time < department.start_time:
                        raise ValidationError({
                            'detail': "Ish vaqtidan oldin kelish mumkin emas",
                            'employee': employee.id,
                            'check_in': check_in
                        })

                    # Kechikishni tekshirish
                    late_threshold = (
                            datetime.combine(self.today, department.start_time) +
                            timedelta(minutes=15)
                    ).time()

                    if check_in_time > late_threshold:
                        item['status'] = 'LATE'

                    # Check out vaqtini tekshirish
                    if check_out:
                        check_out_time = datetime.strptime(check_out, '%H:%M').time()

                        if check_out_time <= check_in_time:
                            raise ValidationError({
                                'detail': "Chiqish vaqti kirish vaqtidan oldin bo'lishi mumkin emas",
                                'employee': employee.id,
                                'check_in': check_in,
                                'check_out': check_out
                            })

                        # Qo'shimcha ish vaqtini tekshirish
                        if check_out_time > department.end_time:
                            item['status'] = 'OVERTIME'

                except ValueError:
                    raise ValidationError({
                        'detail': "Noto'g'ri vaqt formati. Format: HH:MM",
                        'employee': employee.id
                    })

    def _validate_time_rules(self):
        """Vaqt bilan bog'liq qoidalarni tekshirish"""
        current_time = timezone.now().time()

        for item in self.data:
            if item['status'] == 'ABSENT':
                continue

            check_in_time = datetime.strptime(item['check_in'], '%H:%M').time()

            # Kelajik vaqtni tekshirish
            if check_in_time > current_time:
                raise ValidationError({
                    'detail': "Kelajik vaqt uchun davomat kiritib bo'lmaydi",
                    'employee': item['employee'],
                    'check_in': item['check_in']
                })

            # Check out vaqtini tekshirish
            if item.get('check_out'):
                check_out_time = datetime.strptime(item['check_out'], '%H:%M').time()

                if check_out_time > current_time:
                    raise ValidationError({
                        'detail': "Kelajik vaqt uchun chiqish vaqtini kiritib bo'lmaydi",
                        'employee': item['employee'],
                        'check_out': item['check_out']
                    })

    # def _validate_salary_rules(self):
    #     """Ish haqi hisoblash uchun kerakli maydonlarni tekshirish"""
    #     for item in self.data:
    #         if item['status'] == 'ABSENT':
    #             continue
    #
    #         employee = self.employees[item['employee']]
    #
    #         # AUP xodimlar uchun
    #         if employee.type == 'aup':
    #             if not hasattr(employee, 'aup_employees'):
    #                 raise ValidationError({
    #                     'detail': "AUP xodim ma'lumotlari topilmadi",
    #                     'employee': employee.id
    #                 })
    #
    #         # Oddiy xodimlar uchun
    #         elif employee.type == 'simple':
    #             if employee.status == 'reserve':
    #                 if not hasattr(employee, 'reserve_employees'):
    #                     raise ValidationError({
    #                         'detail': "Reserve xodim ma'lumotlari topilmadi",
    #                         'employee': employee.id
    #                     })
    #             elif employee.status == 'working':
    #                 if not hasattr(employee, 'simple_employees'):
    #                     raise ValidationError({
    #                         'detail': "Oddiy xodim ma'lumotlari topilmadi",
    #                         'employee': employee.id
    #                     })
    #
    #                 if employee.payment_type not in ['hourly', 'piece_work']:
    #                     raise ValidationError({
    #                         'detail': "Noto'g'ri ish haqi turi",
    #                         'employee': employee.id,
    #                         'payment_type': employee.payment_type
    #                     })
