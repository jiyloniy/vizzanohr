from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.utils.timezone import make_naive

from employer.models.models import Attendance
from employer.models.salary import Salary


class AttendanceSalaryCalculator:
    """Davomat bo'yicha ish haqi hisoblovchi servis"""

    def __init__(self, attendance: Attendance):
        self.attendance = attendance
        self.employee = attendance.employee
        self.check_in = attendance.check_in
        self.check_out = attendance.check_out

    def calculate(self):
        """Ish haqini hisoblash"""
        if not self.check_out:
            return None  # Check out qilinmagan bo'lsa hisoblanmaydi

        try:
            with transaction.atomic():
                print(self.check_out)
                print(self.check_in)
                # Ishlagan vaqtni hisoblash (soatda)
                check_in_naive = make_naive(self.check_in) if self.check_in.tzinfo else self.check_in
                time_diff = self.check_out - check_in_naive
                total_hours = Decimal(str(time_diff.total_seconds() / 3600))

                if self.employee.type == 'aup':
                    return self._calculate_aup_salary(total_hours)
                elif self.employee.type == 'simple':
                    return self._calculate_simple_salary(total_hours)
                else:
                    raise ValueError(f"Noto'g'ri xodim turi: {self.employee.type}")

        except Exception as e:
            raise ValueError(f"Ish haqi hisoblashda xatolik: {str(e)}")

    def _calculate_aup_salary(self, total_hours):
        """AUP xodimlar ish haqini hisoblash"""
        aup_data = self.employee.aup_employees
        working_hours = Decimal(str(aup_data.working_hours))
        hourly_rate = Decimal(str(aup_data.hourly_rate))

        # Ish soatlari va qo'shimcha soatlarni hisoblash
        # if total_hours > working_hours:
        #     self.attendance.work_hours = working_hours
        #     self.attendance.overtime_hours = total_hours - working_hours
        # else:
        #     self.attendance.work_hours = total_hours
        #     self.attendance.overtime_hours = 0

        # Ish haqi hisoblash
        amount = total_hours * hourly_rate

        self._save_salary(amount)
        self.attendance.save()
        return amount

    def _calculate_simple_salary(self, total_hours):
        """Oddiy xodimlar ish haqini hisoblash"""
        if self.employee.status == 'reserv':
            return self._calculate_reserve_salary(total_hours)
        elif self.employee.status == 'working':
            return self._calculate_working_salary(total_hours)
        else:
            raise ValueError(f"Noto'g'ri xodim statusi: {self.employee.status}")

    def _calculate_reserve_salary(self, total_hours):
        """Reserve xodimlar ish haqini hisoblash"""
        reserve_data = self.employee.reserve_employees
        salary_rate = Decimal(str(reserve_data.starting_salary))

        # Bo'lim ish vaqtini olish
        department = self.employee.department
        start_time = department.start_time
        end_time = department.end_time

        # Kunlik ish soatini hisoblash
        day_start = datetime.combine(datetime.today(), start_time)
        day_end = datetime.combine(datetime.today(), end_time)
        total_day_hours = Decimal(str((day_end - day_start).total_seconds() / 3600))

        # Ish soatlari va qo'shimcha soatlarni hisoblash
        # if total_hours > total_day_hours:
        #     self.attendance.work_hours = total_day_hours
        #     self.attendance.overtime_hours = total_hours - total_day_hours
        # else:
        #     self.attendance.work_hours = total_hours
        #     self.attendance.overtime_hours = 0

        # Ish haqi hisoblash
        amount = total_hours * salary_rate

        self._save_salary(amount)
        self.attendance.save()
        return amount

    def _calculate_working_salary(self, total_hours):
        """Ishlaydigan xodimlar ish haqini hisoblash"""
        if self.employee.payment_type != 'hourly':
            raise ValueError("Faqat soatbay to'lov turi uchun hisoblash mumkin")

        simple_data = self.employee.simple_employees
        working_hours = Decimal(str(simple_data.working_hours))
        hourly_rate = Decimal(str(simple_data.hourly_rate))

        # Ish soatlari va qo'shimcha soatlarni hisoblash
        # if total_hours > working_hours:
        #     self.attendance.work_hours = working_hours
        #     self.attendance.overtime_hours = total_hours - working_hours
        # else:
        #     self.attendance.work_hours = total_hours
        #     self.attendance.overtime_hours = 0

        # Ish haqi hisoblash
        amount = total_hours * hourly_rate

        self._save_salary(amount)
        self.attendance.save()
        return amount

    def _save_salary(self, amount):
        """Hisoblangan ish haqini saqlash"""
        Salary.objects.update_or_create(
            date=self.check_in.date(),
            employee=self.employee,
            defaults={'amount': amount}
        )
