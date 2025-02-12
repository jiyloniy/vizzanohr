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
        self.today = datetime.now().date()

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

            date_obj = datetime.strptime(item['date'], '%Y-%m-%d').date()

            if date_obj < datetime.now().date():
                raise ValidationError({
                    'detail': "faqat bugungi sanalarni tekshirish mumkin",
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


from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from django.core.exceptions import ValidationError


class AttendancePatchValidator:
    """Davomat ma'lumotlarini yangilash uchun kuchaytirilgan validator"""

    REQUIRED_FIELDS_BY_STATUS = {
        'ABSENT': ['comment', 'date'],
        'PRESENT': ['check_in', 'check_out'],
        'LATE': ['check_in', 'check_out'],
        'OVERTIME': ['check_in', 'check_out']
    }

    def __init__(self, data: Dict[str, Any], attendance: 'Attendance'):
        self.data = data
        self.attendance = attendance
        self.employee = attendance.employee
        self.department = attendance.employee.department
        self.old_status = attendance.status
        self.old_check_in = attendance.check_in
        self.old_check_out = attendance.check_out
        self.errors = []
        self.cleaned_data = {}

    def validate(self) -> bool:
        """
        Barcha validatsiyalarni ketma-ket ishga tushirish
        Xatolar bo'lsa ValidationError ko'taradi
        """
        try:
            self._validate_employee_status()
            print('validadte _validate_employee_status', 1)
            self._validate_base_data()
            print('_validate_base_data', 1)
            self._validate_status_change()
            print('_validate_status_change', 1)
            self._validate_time_data()
            print('_validate_time_data', 1)

            if self.errors:
                raise ValidationError({
                    'detail': "Validatsiya xatoliklari mavjud",
                    'errors': self.errors
                })

            return True

        except Exception as e:
            if not isinstance(e, ValidationError):
                self.errors.append(str(e))
                raise ValidationError({
                    'detail': "Validatsiya paytida xatolik yuz berdi",
                    'errors': self.errors
                })
            raise

    def _validate_employee_status(self):
        """Xodim statusini tekshirish"""
        if self.employee.status == 'kicked':
            self.errors.append("Ishdan bo'shatilgan xodim uchun davomat o'zgartirib bo'lmaydi")

        if not self.employee.department:
            self.errors.append("Xodim hech qaysi bo'limga biriktirilmagan")

    def _validate_base_data(self):
        """
        Asosiy ma'lumotlarni validatsiya qilish
        - Majburiy maydonlar
        - Ma'lumotlar formati
        - Qiymatlar chegarasi
        """
        status = self.data.get('status')
        if status and status not in dict(self.attendance.ATTENDANCE_STATUS):
            self.errors.append({
                'field': 'status',
                'detail': "Noto'g'ri davomat statusi",
                'allowed_values': list(dict(self.attendance.ATTENDANCE_STATUS).keys())
            })

        # Yangi status uchun majburiy maydonlarni tekshirish
        if status:
            required_fields = self.REQUIRED_FIELDS_BY_STATUS.get(status, [])
            missing_fields = [
                field for field in required_fields
                if not self.data.get(field) and not getattr(self.attendance, field)
            ]
            if missing_fields:
                self.errors.append({
                    'field': 'required_fields',
                    'detail': f"{status} statusi uchun quyidagi maydonlar to'ldirilishi shart",
                    'missing_fields': missing_fields
                })

        # Comment validatsiya
        comment = self.data.get('comment')
        if comment is not None:
            if not isinstance(comment, str):
                self.errors.append({
                    'field': 'comment',
                    'detail': "Comment matn ko'rinishida bo'lishi kerak"
                })
            elif len(comment.strip()) < 3:
                self.errors.append({
                    'field': 'comment',
                    'detail': "Comment kamida 3 ta belgidan iborat bo'lishi kerak"
                })

    def _validate_status_change(self):
        """Status o'zgarishini validatsiya qilish"""
        new_status = self.data.get('status')
        if not new_status:
            return

        # ABSENT statusiga o'tish
        if new_status == 'ABSENT':
            if not self.data.get('comment'):
                self.errors.append({
                    'field': 'comment',
                    'detail': "Kelmagan xodim uchun sabab ko'rsatilishi shart"
                })

        # ABSENT statusidan chiqish
        elif self.old_status == 'ABSENT' and new_status != 'ABSENT':
            if not self.data.get('check_in'):
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Kelgan xodim uchun kirish vaqti ko'rsatilishi shart"
                })
            if not self.data.get('check_out'):
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Kelgan xodim uchun kirish vaqti ko'rsatilishi shart"
                })

    def _validate_time_data(self):
        """
        Vaqt ma'lumotlarini validatsiya qilish
        - Format
        - Mantiqiy ketma-ketlik
        - Chegaralar
        """
        check_in = self._parse_datetime('check_in')
        print('1123')
        check_out = self._parse_datetime('check_out')
        print('123')
        if not check_in and not check_out:
            return

        current_time = datetime.now()
        attendance_date = self.attendance.date
        print(check_in, check_out, current_time, attendance_date)
        # Kirish vaqti validatsiyasi
        if check_in:
            print('kirdi')
            # Sana tekshirish
            if check_in.date() != attendance_date:
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Kirish vaqti davomatning sanasiga mos kelishi kerak"
                })

            # Kelajak vaqt tekshirish
            if check_in > current_time:
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Kirish vaqti kelajak vaqt bo'lishi mumkin emas"
                })

            # Bo'lim ish vaqtiga moslik
            dept_start_time = datetime.combine(attendance_date, self.department.start_time)
            if check_in < dept_start_time - timedelta(minutes=15):
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Bo'lim ish boshlanish vaqtidan 30 daqiqadan oldin kirish mumkin emas"
                })

        # Chiqish vaqti validatsiyasi
        print('salomat')
        if check_out:
            print('kirdi2')
            if not (check_in or self.old_check_in):
                self.errors.append({
                    'field': 'check_out',
                    'detail': "Chiqish vaqtini kiritish uchun kirish vaqti bo'lishi shart"
                })

            # Sana tekshirish
            # if check_out.date() != attendance_date:
            #     self.errors.append({
            #         'field': 'check_out',
            #         'detail': "Chiqish vaqti davomatning sanasiga mos kelishi kerak"
            #     })

            # Kelajak vaqt tekshirish
            # if check_out > current_time:
            #     self.errors.append({
            #         'field': 'check_out',
            #         'detail': "Chiqish vaqti kelajak vaqt bo'lishi mumkin emas"
            #     })

            # Kirish va chiqish vaqti ketma-ketligi
            print("kirdi3")
            actual_check_in = check_in or self.old_check_in
            print("kirdi4")
            if actual_check_in and check_out <= actual_check_in:
                print("kirdi5")
                self.errors.append({
                    'field': 'check_out',
                    'detail': "Chiqish vaqti kirish vaqtidan oldin bo'lishi mumkin emas"
                })

            # Minimal ishlash vaqti
            # if actual_check_in:
            #     work_duration = (check_out - actual_check_in).total_seconds() / 3600
            #     if work_duration < 1:
            #         self.errors.append({
            #             'field': 'check_out',
            #             'detail': "Minimal ishlash vaqti 1 soat bo'lishi kerak"
            #         })

        # def _validate_business_rules(self):
        """Biznes qoidalari validatsiyasi"""
        # Kelmagan kunni o'zgartirish cheklovi
        # if (self.old_status == 'ABSENT' and
        #         self.attendance.date < (timezone.now().date() - timedelta(days=3))):
        #     self.errors.append("3 kundan oldingi 'kelmagan' statusini o'zgartirib bo'lmaydi")

        # Ish vaqti chegarasi
        # check_in = self._parse_datetime('check_in')
        # check_out = self._parse_datetime('check_out')

        # if check_in and check_out:
        #     work_hours = (check_out - check_in).total_seconds() / 3600
        #     if work_hours > 16:
        #         self.errors.append("Kunlik ish vaqti 16 soatdan oshmasligi kerak")

        # Status va vaqt mosligini tekshirish
        # new_status = self.data.get('status')
        # if new_status == 'OVERTIME' and check_out:
        #     dept_end = datetime.combine(self.attendance.date, self.department.end_time)
        #     if check_out <= dept_end:
        #         self.errors.append("OVERTIME status uchun ish vaqtidan keyin chiqish bo'lishi kerak")

    def _parse_datetime(self, field: str) -> Optional[datetime]:
        """DateTime formatini tekshirish va parse qilish"""
        value = self.data.get(field)
        if not value:
            return None

        try:
            return datetime.strptime(value, '%Y-%m-%dT%H:%M:%S.%f')
        except ValueError:
            self.errors.append({
                'field': field,
                'detail': f"Noto'g'ri sana/vaqt formati. Format: YYYY-MM-DDThh:mm:ss.xxxxxx",
                'received_value': value
            })
            return None

    def get_cleaned_data(self) -> Dict[str, Any]:
        """
        Validatsiyadan o'tgan ma'lumotlarni qaytarish
        Faqat validate() dan keyin chaqirish kerak
        """
        if self.errors:
            raise ValidationError("Validatsiya amalga oshmagan")

        return self.cleaned_data
