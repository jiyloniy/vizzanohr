from django.db import models

from employer.models.models import Branch


class Calendar(models.Model):

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    date = models.DateField()
    name = models.CharField(max_length=300,null=True,blank=True)
    is_notworkday = models.BooleanField(default=False)
    is_holiday = models.BooleanField(default=False)
    def __str__(self):
        return self.name

    class Meta:
        unique_together = ('branch', 'date')
        ordering = ['date']
        verbose_name_plural = 'calendars'
        db_table = 'calendars'

#
# from django.db import models
# from django.utils import timezone
#
#
# class AttendanceBonus(models.Model):
#     """Davomat bo'yicha bonus"""
#
#     STATUS_CHOICES = [
#         ('ACTIVE', 'Faol'),
#         ('INACTIVE', 'Faol emas'),
#     ]
#
#     PERIOD_CHOICES = [
#         ('DAILY', 'Kunlik'),
#         ('WEEKLY', 'Haftalik'),
#         ('MONTHLY', 'Oylik'),
#     ]
#
#     name = models.CharField("Nomi", max_length=100)
#     description = models.TextField("Tavsifi", blank=True)
#     status = models.CharField("Holati", max_length=20, choices=STATUS_CHOICES, default='ACTIVE')
#
#     # Bonus davri
#     period_type = models.CharField("Davr turi", max_length=20, choices=PERIOD_CHOICES, default='MONTHLY')
#
#     # Davomat shartlari
#     min_attendance_percentage = models.DecimalField("Minimal davomat foizi", max_digits=5, decimal_places=2, default=80)
#
#     # Dam olish kunlarni hisobga olish
#     include_non_workdays = models.BooleanField("Ish kuni bo'lmagan kunlarni qo'shish", default=False,
#                                                help_text="Agar belgilansa, ish kuni bo'lmagan kunlar ham davomatga qo'shiladi")
#
#     # Bonus miqdori
#     amount = models.DecimalField("Miqdori", max_digits=15, decimal_places=2, default=0)
#
#     # Boshqaruv ma'lumotlari
#     branch = models.ForeignKey('Branch', on_delete=models.CASCADE, null=True, blank=True)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def __str__(self):
#         return self.name
#
#     class Meta:
#         db_table = 'attendance_bonus'
#         verbose_name = "Davomat bonusi"
#         verbose_name_plural = "Davomat bonuslari"
#
#
# class EmployeeBonusCalculation(models.Model):
#     """Xodimlar uchun hisoblangan bonuslar"""
#
#     STATUS_CHOICES = [
#         ('CALCULATED', 'Hisoblangan'),
#         ('PAID', 'To\'langan'),
#         ('CANCELLED', 'Bekor qilingan'),
#     ]
#
#     employee = models.ForeignKey('Employees', on_delete=models.CASCADE)
#     bonus = models.ForeignKey(AttendanceBonus, on_delete=models.CASCADE)
#
#     # Hisob davri
#     period_start = models.DateField("Davr boshlanishi")
#     period_end = models.DateField("Davr tugashi")
#
#     # Hisoblash natijalari
#     attendance_days = models.PositiveIntegerField("Kelgan kunlar soni", default=0)
#     total_working_days = models.PositiveIntegerField("Jami ish kunlari soni", default=0)
#     attendance_percentage = models.DecimalField("Davomat foizi", max_digits=5, decimal_places=2, default=0)
#
#     # Kunlar hisobi
#     days_present = models.PositiveIntegerField("Kelgan kunlar", default=0)
#     days_absent = models.PositiveIntegerField("Kelmagan kunlar", default=0)
#     days_non_working = models.PositiveIntegerField("Ish kuni bo'lmagan kunlar", default=0)
#
#     # Bonus miqdori va holati
#     amount = models.DecimalField("Miqdori", max_digits=15, decimal_places=2, default=0)
#     status = models.CharField("Holati", max_length=20, choices=STATUS_CHOICES, default='CALCULATED')
#
#     # To'lov ma'lumotlari
#     paid_at = models.DateTimeField("To'langan sana", null=True, blank=True)
#     paid_by = models.ForeignKey('Employees', on_delete=models.SET_NULL,
#                                 related_name='paid_bonuses', null=True, blank=True)
#
#     notes = models.TextField("Izohlar", blank=True)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def __str__(self):
#         return f"{self.employee.name} - {self.bonus.name} ({self.period_start} - {self.period_end})"
#
#     def recalculate(self):
#         """Bonusni qayta hisoblash"""
#         if self.status == 'PAID':
#             raise ValueError("To'langan bonuslarni qayta hisoblash mumkin emas")
#
#         # Xodimning filialini olish
#         branch = self.employee.branch
#
#         # Tanlangan davr uchun kalendar ma'lumotlarini olish
#         calendar_days = Calendar.objects.filter(
#             branch=branch,
#             date__gte=self.period_start,
#             date__lte=self.period_end
#         )
#
#         # Davomat ma'lumotlarini olish
#         attendances = self.employee.attendances.filter(
#             date__gte=self.period_start,
#             date__lte=self.period_end
#         )
#
#         # Kelgan kunlar soni (PRESENT status bilan)
#         present_days = attendances.filter(~Q(status='ABSENT'))
#         self.days_present = present_days.count()
#
#         # Ish kuni bo'lmagan kunlar sonini hisoblash
#         non_workdays = calendar_days.filter(is_notworkday=True)
#         self.days_non_working = non_workdays.count()
#
#         # Ish kunlari sonini hisoblash
#         total_days = (self.period_end - self.period_start).days + 1
#
#         # Ish kunlarini aniqlash
#         if self.bonus.include_non_workdays:
#             # Barcha kunlarni hisobga olish
#             self.total_working_days = total_days
#         else:
#             # Ish kuni bo'lmagan kunlarni hisobga olmaslik
#             self.total_working_days = total_days - self.days_non_working
#
#         # Kelmagan kunlar soni
#         self.days_absent = self.total_working_days - self.days_present
#
#         # Kelgan kunlar sonini yangilash
#         self.attendance_days = self.days_present
#
#         # Davomat foizini hisoblash
#         if self.total_working_days > 0:
#             self.attendance_percentage = (self.attendance_days / self.total_working_days) * 100
#         else:
#             self.attendance_percentage = 0
#
#         # Bonusni hisoblash
#         if self.attendance_percentage >= self.bonus.min_attendance_percentage:
#             self.amount = self.bonus.amount
#         else:
#             self.amount = 0
#
#         self.status = 'CALCULATED'
#         self.save()
#
#         return self.amount
#
#     def mark_as_paid(self, paid_by=None):
#         """Bonusni to'langan deb belgilash"""
#         if self.status == 'PAID':
#             raise ValueError("Bu bonus allaqachon to'langan")
#
#         self.status = 'PAID'
#         self.paid_at = timezone.now()
#         if paid_by:
#             self.paid_by = paid_by
#         self.save()
#
#     def cancel(self):
#         """Bonusni bekor qilish"""
#         if self.status == 'PAID':
#             raise ValueError("To'langan bonuslarni bekor qilish mumkin emas")
#
#         self.status = 'CANCELLED'
#         self.save()
#
#     class Meta:
#         db_table = 'employee_bonus_calculation'
#         verbose_name = "Xodim bonusi hisobi"
#         verbose_name_plural = "Xodim bonuslari hisobi"
#         indexes = [
#             models.Index(fields=['employee', 'period_start', 'period_end']),
#             models.Index(fields=['status']),
#         ]
