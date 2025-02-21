from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from django.core.exceptions import ValidationError

from employer.models.models import Attendance


class AttendancePatchValidatorQrcode:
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
            # self._validate_employee_status()
            print('_validate_base_data', 1)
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

    def _validate_time_data(self):
        """
        Vaqt ma'lumotlarini validatsiya qilish
        - Format
        - Mantiqiy ketma-ketlik
        - Chegaralar
        """
        check_in = self._parse_datetime('check_in')
        print('1123')
        if not check_in :
            return

        current_time = datetime.now()
        attendance_date = self.attendance.date
        print(check_in,  current_time, attendance_date)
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
            print(check_in,current_time)
            if check_in.date() > current_time.date():
                self.errors.append({
                    'field': 'check_in',
                    'detail': "Kirish vaqti kelajak vaqt bo'lishi mumkin emas"
                })
            print(check_in, current_time)


        # Chiqish vaqti validatsiyasi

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
