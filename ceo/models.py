from datetime import timedelta, datetime

from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.utils import timezone

from employer.models.models import Branch, Employees


class Calendar(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    date = models.DateField()
    name = models.CharField(max_length=300, null=True, blank=True)
    is_notworkday = models.BooleanField(default=False)
    is_holiday = models.BooleanField(default=False)

    def __str__(self):
        return self.name

    class Meta:
        unique_together = ('branch', 'date')
        ordering = ['date']
        verbose_name_plural = 'calendars'
        db_table = 'calendars'


class BonusCalculationType(models.TextChoices):
    """Bonus hisoblash usullari"""
    PERCENTAGE = 'PERCENTAGE', 'Davomat foizi'
    CONSECUTIVE_DAYS = 'CONSECUTIVE_DAYS', 'Uzluksiz kelgan kunlar'
    TOTAL_DAYS = 'TOTAL_DAYS', 'Jami kelgan kunlar'
    PERIOD_COMPLETE = 'PERIOD_COMPLETE', 'Davr uchun to\'liq davomat'
    CUSTOM = 'CUSTOM', 'Maxsus shart'


class BonusPeriodType(models.TextChoices):
    """Bonus davri turlari"""
    DAILY = 'DAILY', 'Kunlik'
    WEEKLY = 'WEEKLY', 'Haftalik'
    MONTHLY = 'MONTHLY', 'Oylik'
    QUARTERLY = 'QUARTERLY', 'Choraklik'
    YEARLY = 'YEARLY', 'Yillik'
    CUSTOM = 'CUSTOM', 'Maxsus davr'


class AttendanceBonus(models.Model):
    """Universal davomat bonusi modeli"""

    name = models.CharField("Nomi", max_length=100)
    description = models.TextField("Tavsifi", blank=True)
    is_active = models.BooleanField("Faol", default=True)

    # Bonus davri
    period_type = models.CharField(
        "Davr turi",
        max_length=20,
        choices=BonusPeriodType.choices,
        default=BonusPeriodType.MONTHLY
    )
    custom_period_days = models.PositiveIntegerField(
        "Maxsus davr kunlari",
        null=True,
        blank=True,
        help_text="Agar 'Maxsus davr' tanlangan bo'lsa, kunlar sonini kiriting"
    )

    # Hisoblash usuli
    calculation_type = models.CharField(
        "Hisoblash usuli",
        max_length=20,
        choices=BonusCalculationType.choices,
        default=BonusCalculationType.PERCENTAGE
    )

    # Davomat shartlari - universal variantlar
    min_attendance_percentage = models.DecimalField(
        "Minimal davomat foizi",
        max_digits=5,
        decimal_places=2,
        default=80,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Foiz asosidagi hisoblash uchun"
    )

    min_consecutive_days = models.PositiveIntegerField(
        "Minimal uzluksiz kunlar",
        null=True,
        blank=True,
        help_text="Uzluksiz kelish uchun talab qilinadigan minimal kunlar soni"
    )

    min_total_days = models.PositiveIntegerField(
        "Minimal jami kunlar",
        null=True,
        blank=True,
        help_text="Davr mobaynida kelish kerak bo'lgan minimal kunlar soni"
    )

    # Qo'shimcha shartlar
    include_non_workdays = models.BooleanField(
        "Ish kuni bo'lmagan kunlarni qo'shish",
        default=False,
        help_text="Agar belgilansa, ish kuni bo'lmagan kunlar ham davomatga qo'shiladi"
    )

    custom_conditions = models.JSONField(
        "Maxsus shartlar",
        default=dict,
        blank=True,
        help_text="Maxsus shartlar JSON formatida"
    )

    # Bonus miqdori
    amount = models.DecimalField(
        "Miqdori",
        max_digits=15,
        decimal_places=2,
        default=0
    )

    # Davriy bonus (masalan, har 30 kun uchun)
    is_recurring = models.BooleanField(
        "Takrorlanuvchi",
        default=False,
        help_text="Agar belgilansa, shart bajarilganda bonus qayta-qayta berilaveradi"
    )

    # Boshqaruv ma'lumotlari
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def get_period_days(self, reference_date=None):
        """
        Davr uchun kunlar sonini qaytaradi
        """
        if not reference_date:
            reference_date = timezone.now().date()

        if self.period_type == BonusPeriodType.CUSTOM and self.custom_period_days:
            return self.custom_period_days

        if self.period_type == BonusPeriodType.DAILY:
            return 1

        if self.period_type == BonusPeriodType.WEEKLY:
            return 7

        if self.period_type == BonusPeriodType.MONTHLY:
            # Joriy oyning kunlari soni
            next_month = reference_date.replace(day=28) + timedelta(days=4)
            last_day = next_month - timedelta(days=next_month.day)
            return last_day.day

        if self.period_type == BonusPeriodType.QUARTERLY:
            # Taxminan 90 kun
            return 90

        if self.period_type == BonusPeriodType.YEARLY:
            # Yil kunlari soni (високосний yilni hisobga olgan holda)
            year = reference_date.year
            if ((year % 400 == 0) or (year % 100 != 0) and (year % 4 == 0)):
                return 366
            return 365

        # Xatolik holati uchun
        return 30

    def get_period_start_end(self, reference_date=None):
        """
        Berilgan sana uchun davr boshlanishi va tugashi sanalarini qaytaradi
        """
        if not reference_date:
            reference_date = timezone.now().date()

        if self.period_type == BonusPeriodType.CUSTOM and self.custom_period_days:
            days = self.custom_period_days
            start_date = reference_date - timedelta(days=days - 1)
            return start_date, reference_date

        if self.period_type == BonusPeriodType.DAILY:
            return reference_date, reference_date

        if self.period_type == BonusPeriodType.WEEKLY:
            # Hafta boshiga qaytish (dushanba=0)
            start_date = reference_date - timedelta(days=reference_date.weekday())
            end_date = start_date + timedelta(days=6)
            return start_date, end_date

        if self.period_type == BonusPeriodType.MONTHLY:
            # Oy boshi va oxiri
            start_date = reference_date.replace(day=1)
            # Oyning oxirgi kuni
            next_month = start_date.replace(day=28) + timedelta(days=4)
            end_date = (next_month - timedelta(days=next_month.day)).replace(day=1) - timedelta(days=1)
            return start_date, end_date

        if self.period_type == BonusPeriodType.QUARTERLY:
            # Chorak boshi va oxiri
            quarter = (reference_date.month - 1) // 3
            start_date = datetime(reference_date.year, quarter * 3 + 1, 1).date()
            if quarter == 3:  # 4-chorak
                end_date = datetime(reference_date.year + 1, 1, 1).date() - timedelta(days=1)
            else:
                end_date = datetime(reference_date.year, (quarter + 1) * 3 + 1, 1).date() - timedelta(days=1)
            return start_date, end_date

        if self.period_type == BonusPeriodType.YEARLY:
            # Yil boshi va oxiri
            start_date = datetime(reference_date.year, 1, 1).date()
            end_date = datetime(reference_date.year, 12, 31).date()
            return start_date, end_date

        # Xatolik holati uchun
        return reference_date, reference_date

    class Meta:
        db_table = 'attendance_bonus'
        verbose_name = "Davomat bonusi"
        verbose_name_plural = "Davomat bonuslari"


class EmployeeBonusCalculation(models.Model):
    """Xodimlar uchun hisoblangan bonuslar"""

    STATUS_CHOICES = [
        ('CALCULATED', 'Hisoblangan'),
        ('PAID', 'To\'langan'),
        ('CANCELLED', 'Bekor qilingan'),
    ]

    employee = models.ForeignKey(Employees, on_delete=models.CASCADE, related_name='bonus_employees')
    bonus = models.ForeignKey(AttendanceBonus, on_delete=models.CASCADE)

    # Hisob davri
    period_start = models.DateField("Davr boshlanishi")
    period_end = models.DateField("Davr tugashi")

    # Hisoblash natijalari
    attendance_days = models.PositiveIntegerField("Kelgan kunlar soni", default=0)
    total_working_days = models.PositiveIntegerField("Jami ish kunlari soni", default=0)
    attendance_percentage = models.DecimalField("Davomat foizi", max_digits=5, decimal_places=2, default=0)

    # Uzluksiz kunlar uchun
    consecutive_days = models.PositiveIntegerField("Uzluksiz kelgan kunlar", default=0)

    # Kunlar hisobi
    days_present = models.PositiveIntegerField("Kelgan kunlar", default=0)
    days_absent = models.PositiveIntegerField("Kelmagan kunlar", default=0)
    days_non_working = models.PositiveIntegerField("Ish kuni bo'lmagan kunlar", default=0)

    # Bonus miqdori va holati
    amount = models.DecimalField("Miqdori", max_digits=15, decimal_places=2, default=0)
    status = models.CharField("Holati", max_length=20, choices=STATUS_CHOICES, default='CALCULATED')

    # Qo'shimcha ma'lumotlar
    calculation_details = models.JSONField("Hisoblash tafsilotlari", default=dict, blank=True)

    # To'lov ma'lumotlari
    paid_at = models.DateTimeField("To'langan sana", null=True, blank=True)
    paid_by = models.ForeignKey(Employees, on_delete=models.SET_NULL,
                                related_name='paid_bonuses', null=True, blank=True)

    notes = models.TextField("Izohlar", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.bonus.name} ({self.period_start} - {self.period_end})"

    def recalculate(self):
        """Bonusni qayta hisoblash"""
        if self.status == 'PAID':
            raise ValueError("To'langan bonuslarni qayta hisoblash mumkin emas")

        # Xodimning filialini olish
        branch = self.employee.branch

        # Tanlangan davr uchun kalendar ma'lumotlarini olish
        calendar_days = Calendar.objects.filter(
            branch=branch,
            date__gte=self.period_start,
            date__lte=self.period_end
        )

        # Davomat ma'lumotlarini olish
        attendances = self.employee.attendances.filter(
            date__gte=self.period_start,
            date__lte=self.period_end
        ).order_by('date')

        # Kelgan kunlar (PRESENT status bilan)
        present_days = attendances.filter(status='PRESENT')
        self.days_present = present_days.count()

        # Ish kuni bo'lmagan kunlar sonini hisoblash
        non_workdays = calendar_days.filter(is_notworkday=True)
        self.days_non_working = non_workdays.count()

        # Jami kunlar soni
        total_days = (self.period_end - self.period_start).days + 1

        # Ish kunlarini aniqlash
        if self.bonus.include_non_workdays:
            # Barcha kunlarni hisobga olish
            self.total_working_days = total_days
        else:
            # Ish kuni bo'lmagan kunlarni hisobga olmaslik
            self.total_working_days = total_days - self.days_non_working

        # Kelmagan kunlar soni
        self.days_absent = self.total_working_days - self.days_present

        # Kelgan kunlar sonini yangilash
        self.attendance_days = self.days_present

        # Davomat foizini hisoblash
        if self.total_working_days > 0:
            self.attendance_percentage = (self.attendance_days / self.total_working_days) * 100
        else:
            self.attendance_percentage = 0

        # Uzluksiz kelgan kunlarni hisoblash
        self.consecutive_days = self._calculate_max_consecutive_days(attendances)

        # Bonus hisoblash
        self._calculate_bonus_amount()

        self.status = 'CALCULATED'
        self.save()

        return self.amount

    def _calculate_max_consecutive_days(self, attendances):
        """
        Uzluksiz kelgan kunlar maksimal sonini hisoblash
        """
        if not attendances.exists():
            return 0

        # Kunlarni ro'yxatga olish
        present_dates = set([a.date for a in attendances.filter(status='PRESENT')])

        # Bo'sh ro'yxat bo'lsa
        if not present_dates:
            return 0

        # Davr oralig'idagi barcha kunlar
        all_dates = []
        current_date = self.period_start
        while current_date <= self.period_end:
            all_dates.append(current_date)
            current_date += timedelta(days=1)

        # Kalendar orqali ish kunlarini aniqlash
        if not self.bonus.include_non_workdays:
            non_workdays = set(Calendar.objects.filter(
                branch=self.employee.branch,
                date__gte=self.period_start,
                date__lte=self.period_end,
                is_notworkday=True
            ).values_list('date', flat=True))

            # Ish kuni bo'lmagan kunlarni olib tashlash
            workdays = [date for date in all_dates if date not in non_workdays]
        else:
            # Barcha kunlarni hisobga olish
            workdays = all_dates

        # Uzluksiz kunlarni hisoblash
        max_consecutive = 0
        current_consecutive = 0

        for date in workdays:
            if date in present_dates:
                current_consecutive += 1
                max_consecutive = max(max_consecutive, current_consecutive)
            else:
                current_consecutive = 0

        return max_consecutive

    def _calculate_bonus_amount(self):
        """
        Bonus miqdorini hisoblash
        """
        calculation_type = self.bonus.calculation_type

        # Hisoblash usuli bo'yicha turli hisoblash
        if calculation_type == BonusCalculationType.PERCENTAGE:
            # Foiz asosida hisoblash
            if self.attendance_percentage >= self.bonus.min_attendance_percentage:
                self.amount = self.bonus.amount
            else:
                self.amount = 0

        elif calculation_type == BonusCalculationType.CONSECUTIVE_DAYS:
            # Uzluksiz kunlar asosida hisoblash
            if self.consecutive_days >= self.bonus.min_consecutive_days:
                self.amount = self.bonus.amount
            else:
                self.amount = 0

        elif calculation_type == BonusCalculationType.TOTAL_DAYS:
            # Jami kelgan kunlar asosida hisoblash
            if self.days_present >= self.bonus.min_total_days:
                self.amount = self.bonus.amount
            else:
                self.amount = 0

        elif calculation_type == BonusCalculationType.PERIOD_COMPLETE:
            # Davr uchun to'liq davomat
            if self.days_present == self.total_working_days:
                self.amount = self.bonus.amount
            else:
                self.amount = 0

        elif calculation_type == BonusCalculationType.CUSTOM:
            # Maxsus shart asosida hisoblash
            self.amount = self._calculate_custom_bonus()

        # Hisoblash tafsilotlarini saqlash
        self.calculation_details = {
            'calculation_type': calculation_type,
            'attendance_percentage': float(self.attendance_percentage),
            'consecutive_days': self.consecutive_days,
            'present_days': self.days_present,
            'total_working_days': self.total_working_days,
            'non_working_days': self.days_non_working,
            'period_start': self.period_start.isoformat(),
            'period_end': self.period_end.isoformat(),
        }

    def _calculate_custom_bonus(self):
        """
        Maxsus shartlar asosida bonusni hisoblash
        """
        custom_conditions = self.bonus.custom_conditions

        if not custom_conditions:
            return 0

        try:
            # Custom conditions JSON formatida bo'lishi kerak
            # Masalan: {"type": "progressive", "thresholds": [{"days": 20, "amount": 100000}, {"days": 25, "amount": 150000}]}
            condition_type = custom_conditions.get('type', '')

            if condition_type == 'progressive':
                # Davomat kunlari soniga qarab progressiv bonus
                thresholds = custom_conditions.get('thresholds', [])

                # Eng yuqori chegarani topish
                max_amount = 0
                for threshold in thresholds:
                    if self.days_present >= threshold['days'] and threshold['amount'] > max_amount:
                        max_amount = threshold['amount']

                return max_amount

            elif condition_type == 'per_day':
                # Har bir kun uchun belgilangan summa
                per_day_amount = custom_conditions.get('per_day_amount', 0)
                return per_day_amount * self.days_present

            elif condition_type == 'percentage_based':
                # Davomat foiziga qarab to'lov
                base_amount = custom_conditions.get('base_amount', self.bonus.amount)
                percentage = self.attendance_percentage
                min_percentage = custom_conditions.get('min_percentage', self.bonus.min_attendance_percentage)

                if percentage < min_percentage:
                    return 0

                percentage_factor = percentage / 100
                return base_amount * percentage_factor

            elif condition_type == 'attendance_tiers':
                # Davomat darajalariga ko'ra to'lov
                tiers = custom_conditions.get('tiers', [])
                percentage = self.attendance_percentage

                for tier in sorted(tiers, key=lambda x: x.get('min_percentage', 0), reverse=True):
                    if percentage >= tier.get('min_percentage', 0):
                        return tier.get('amount', 0)

                return 0

            # Boshqa maxsus hisoblash usullari...

        except Exception as e:
            # Xatolik bo'lsa
            self.notes += f"\nMaxsus hisoblashda xatolik: {str(e)}"
            return 0

        return 0

    def mark_as_paid(self, paid_by=None):
        """Bonusni to'langan deb belgilash"""
        if self.status == 'PAID':
            raise ValueError("Bu bonus allaqachon to'langan")

        self.status = 'PAID'
        self.paid_at = timezone.now()
        if paid_by:
            self.paid_by = paid_by
        self.save()

    def cancel(self):
        """Bonusni bekor qilish"""
        if self.status == 'PAID':
            raise ValueError("To'langan bonuslarni bekor qilish mumkin emas")

        self.status = 'CANCELLED'
        self.save()
