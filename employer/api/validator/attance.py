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
        self.data = data.get('attendance', []) if isinstance(data, dict) else [data]
        self.branch_id = branch_id
        print(branch_id)
        self.employee_ids = [item.get('employee') for item in self.data]
        print([item.get('employee') for item in self.data])
        self.today = timezone.now().date()

    def validate(self):
        """Barcha validatsiyalarni ketma-ket ishga tushirish"""
        self._validate_base_data()
        print(1)
        self._validate_employees()
        print(2)
        self._validate_attendance_rules()
        print(3)
        self._validate_time_rules()
        print(4)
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

            # Format check for check_in and check_out
            if item['status'] != 'ABSENT':
                try:
                    if item.get('check_in'):
                        datetime.strptime(item['check_in'], '%Y-%m-%dT%H:%M:%S.%f')
                    if item.get('check_out'):
                        datetime.strptime(item['check_out'], '%Y-%m-%dT%H:%M:%S.%f')
                except ValueError:
                    raise ValidationError({
                        'detail': "Noto'g'ri sana/vaqt formati. Format: YYYY-MM-DDThh:mm:ss.xxxxxx",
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
                    # Convert ISO format to time for comparison
                    check_in_dt = datetime.strptime(check_in, '%Y-%m-%dT%H:%M:%S.%f')
                    check_in_time = check_in_dt.time()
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
                            datetime.combine(check_in_dt.date(), department.start_time) +
                            timedelta(minutes=15)
                    ).time()

                    if check_in_time > late_threshold:
                        item['status'] = 'LATE'

                    # Check out vaqtini tekshirish
                    if check_out:
                        check_out_dt = datetime.strptime(check_out, '%Y-%m-%dT%H:%M:%S.%f')
                        check_out_time = check_out_dt.time()

                        if check_out_dt <= check_in_dt:
                            raise ValidationError({
                                'detail': "Chiqish vaqti kirish vaqtidan oldin bo'lishi mumkin emas",
                                'employee': employee.id,
                                'check_in': check_in,
                                'check_out': check_out
                            })

                        # Qo'shimcha ish vaqtini tekshirish
                        if check_out_time > department.end_time:
                            item['status'] = 'OVERTIME'

                except ValueError as e:
                    raise ValidationError({
                        'detail': f"Noto'g'ri vaqt formati: {str(e)}",
                        'employee': employee.id
                    })

    def _validate_time_rules(self):
        """Vaqt bilan bog'liq qoidalarni tekshirish"""
        current_time = datetime.now()

        for item in self.data:
            if item['status'] == 'ABSENT':
                continue

            try:
                check_in_dt = datetime.strptime(item['check_in'], '%Y-%m-%dT%H:%M:%S.%f')
                print(current_time)

                print(check_in_dt)
                # Kelajik vaqtni tekshirish
                if check_in_dt > current_time:
                    raise ValidationError({
                        'detail': "Kelajik vaqt uchun davomat kiritib bo'lmaydi",
                        'employee': item['employee'],
                        'check_in': item['check_in']
                    })

                # Check out vaqtini tekshirish

            except ValueError as e:
                raise ValidationError({
                    'detail': f"Noto'g'ri vaqt formati: {str(e)}",
                    'employee': item['employee']
                })
