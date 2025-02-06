from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Salary(models.Model):
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField()
    paid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.employee.name

    class Meta:
        db_table = 'salary'
        managed = True

#
# class SalaryPayment(models.Model):
#     """Maosh to'lovlari"""
#     salaries = models.ManyToManyField(
#         'Salary',
#         verbose_name=_('Kunlik maoshlar'),
#         help_text=_('Qaysi kunlik maoshlar uchun to\'lov qilingan')
#     )
#     amount = models.DecimalField(
#         _('To\'lov summasi'),
#         max_digits=10,
#         decimal_places=2
#     )
#     payment_date = models.DateField(_('To\'lov sanasi'))
#     paid_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_('To\'lovchi')
#     )
#     reason = models.CharField(
#         _('To\'lov sababi'),
#         max_length=255,
#         help_text=_('Masalan: Oylik maosh, Avans va h.k.')
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'salary_payments'
#         managed = True
#         ordering = ['-payment_date']
#
#     def __str__(self):
#         return f"To'lov {self.payment_date} - {self.amount}"
#
#
# class EmployeeSalaryHistory(models.Model):
#     """Ishchilarga maosh to'lash tarixi"""
#     employee = models.ForeignKey(
#         'Employees',
#         on_delete=models.PROTECT,
#         related_name='salary_history',
#         verbose_name=_('Ishchi')
#     )
#     amount = models.DecimalField(
#         _('Summa'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#     period_start = models.DateField(_('Davr boshi'))
#     period_end = models.DateField(_('Davr oxiri'))
#     payment_date = models.DateField(_("To'lov sanasi"))
#
#     payment_type = models.CharField(
#         _("To'lov turi"),
#         max_length=20,
#         choices=[
#             ('CASH', 'Naqd'),
#             ('CARD', 'Plastik'),
#             ('TRANSFER', "O'tkazma")
#         ],
#         default='CASH'
#     )
#
#     paid_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_("To'lovchi")
#     )
#     comment = models.TextField(
#         _('Izoh'),
#         blank=True,
#         null=True
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'employee_salary_history'
#         ordering = ['-payment_date']
#         verbose_name = _('Maosh tarixi')
#         verbose_name_plural = _('Maosh tarixi')
#
#     def __str__(self):
#         return f"{self.employee.name} - {self.amount} ({self.payment_date})"
#
#
# class EmployeeAdvance(models.Model):
#     """Ishchilarga avans berish"""
#     employee = models.ForeignKey(
#         'Employees',
#         on_delete=models.PROTECT,
#         related_name='advances',
#         verbose_name=_('Ishchi')
#     )
#     amount = models.DecimalField(
#         _('Avans summasi'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#     issue_date = models.DateField(_('Berilgan sana'))
#
#     payment_type = models.CharField(
#         _("To'lov turi"),
#         max_length=20,
#         choices=[
#             ('CASH', 'Naqd'),
#             ('CARD', 'Plastik'),
#             ('TRANSFER', "O'tkazma")
#         ],
#         default='CASH'
#     )
#
#     given_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_('Beruvchi')
#     )
#
#     will_be_deducted = models.BooleanField(
#         _('Maoshdan ushlab qolinadimi?'),
#         default=True,
#         help_text=_('Keyingi maoshdan ushlab qolinadimi?')
#     )
#     deducted = models.BooleanField(
#         _('Ushlab qolindimi?'),
#         default=False
#     )
#     comment = models.TextField(
#         _('Izoh'),
#         blank=True,
#         null=True
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'employee_advances'
#         ordering = ['-issue_date']
#         verbose_name = _('Avans')
#         verbose_name_plural = _('Avanslar')
#
#     def __str__(self):
#         return f"{self.employee.name} - {self.amount} ({self.issue_date})"
#
#
# class EmployeeLoan(models.Model):
#     """Ishchilarga qarz berish"""
#     employee = models.ForeignKey(
#         'Employees',
#         on_delete=models.PROTECT,
#         related_name='loans',
#         verbose_name=_('Ishchi')
#     )
#     amount = models.DecimalField(
#         _('Qarz summasi'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#     remaining_amount = models.DecimalField(
#         _('Qolgan summa'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#
#     issue_date = models.DateField(_('Berilgan sana'))
#     due_date = models.DateField(_('Qaytarish sanasi'))
#
#     payment_type = models.CharField(
#         _("To'lov turi"),
#         max_length=20,
#         choices=[
#             ('CASH', 'Naqd'),
#             ('CARD', 'Plastik'),
#             ('TRANSFER', "O'tkazma")
#         ],
#         default='CASH'
#     )
#
#     monthly_deduction_amount = models.DecimalField(
#         _('Oylik ushlab qolish summasi'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)],
#         help_text=_('Har oyda maoshdan ushlab qolinadigan summa')
#     )
#
#     status = models.CharField(
#         _('Holati'),
#         max_length=20,
#         choices=[
#             ('ACTIVE', 'Aktiv'),
#             ('PAID', 'Qaytarilgan'),
#             ('PARTIALLY_PAID', 'Qisman qaytarilgan'),
#             ('OVERDUE', "Muddati o'tgan")
#         ],
#         default='ACTIVE'
#     )
#
#     given_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_('Beruvchi')
#     )
#     purpose = models.CharField(
#         _('Maqsadi'),
#         max_length=255
#     )
#     comment = models.TextField(
#         _('Izoh'),
#         blank=True,
#         null=True
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'employee_loans'
#         ordering = ['-issue_date']
#         verbose_name = _('Qarz')
#         verbose_name_plural = _('Qarzlar')
#
#     def __str__(self):
#         return f"{self.employee.name} - {self.amount} ({self.issue_date})"
#
#
# class LoanRepayment(models.Model):
#     """Qarz qaytarish to'lovlari"""
#     loan = models.ForeignKey(
#         EmployeeLoan,
#         on_delete=models.PROTECT,
#         related_name='repayments',
#         verbose_name=_('Qarz')
#     )
#     amount = models.DecimalField(
#         _("To'lov summasi"),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#     payment_date = models.DateField(_("To'lov sanasi"))
#
#     payment_type = models.CharField(
#         _("To'lov turi"),
#         max_length=20,
#         choices=[
#             ('CASH', 'Naqd'),
#             ('CARD', 'Plastik'),
#             ('TRANSFER', "O'tkazma"),
#             ('SALARY_DEDUCTION', 'Maoshdan ushlab qolish')
#         ],
#         default='CASH'
#     )
#
#     received_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_('Qabul qiluvchi')
#     )
#     comment = models.TextField(
#         _('Izoh'),
#         blank=True,
#         null=True
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'loan_repayments'
#         ordering = ['-payment_date']
#         verbose_name = _('Qarz qaytarish')
#         verbose_name_plural = _('Qarz qaytarishlar')
#
#     def __str__(self):
#         return f"{self.loan.employee.name} - {self.amount} ({self.payment_date})"
#
#     # def save(self, *args, **kwargs):
#     #     """Qarz qoldig'ini yangilash"""
#     #     super().save(*args, **kwargs)
#     #     loan = self.loan
#     #
#     #     # Jami to'langan summani hisoblash
#     #     total_paid = loan.repayments.aggregate(
#     #         total=models.Sum('amount')
#     #     )['total'] or 0
#     #
#     #     # Qolgan summani yangilash
#     #     loan.remaining_amount = loan.amount - total_paid
#     #
#     #     # Status ni yangilash
#     #     if loan.remaining_amount <= 0:
#     #         loan.status = 'PAID'
#     #     elif loan.remaining_amount < loan.amount:
#     #         loan.status = 'PARTIALLY_PAID'
#     #     elif loan.due_date < models.timezone.now().date():
#     #         loan.status = 'OVERDUE'
#     #
#     #     loan.save()
#
#
# class SalaryDeduction(models.Model):
#     """Maoshdan ushlab qolishlar"""
#     employee = models.ForeignKey(
#         'Employees',
#         on_delete=models.PROTECT,
#         related_name='salary_deductions',
#         verbose_name=_('Ishchi')
#     )
#     amount = models.DecimalField(
#         _('Summa'),
#         max_digits=12,
#         decimal_places=2,
#         validators=[MinValueValidator(0)]
#     )
#     deduction_date = models.DateField(_('Sana'))
#
#     deduction_type = models.CharField(
#         _('Ushlab qolish turi'),
#         max_length=20,
#         choices=[
#             ('ADVANCE', 'Avans'),
#             ('LOAN', 'Qarz'),
#             ('OTHER', 'Boshqa')
#         ]
#     )
#
#     related_advance = models.ForeignKey(
#         EmployeeAdvance,
#         on_delete=models.PROTECT,
#         null=True,
#         blank=True,
#         verbose_name=_('Avans')
#     )
#     related_loan = models.ForeignKey(
#         EmployeeLoan,
#         on_delete=models.PROTECT,
#         null=True,
#         blank=True,
#         verbose_name=_('Qarz')
#     )
#
#     deducted_by = models.ForeignKey(
#         'user.User',
#         on_delete=models.PROTECT,
#         verbose_name=_('Ushlab qoluvchi')
#     )
#     reason = models.CharField(
#         _('Sabab'),
#         max_length=255
#     )
#     comment = models.TextField(
#         _('Izoh'),
#         blank=True,
#         null=True
#     )
#
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     class Meta:
#         db_table = 'salary_deductions'
#         ordering = ['-deduction_date']
#         verbose_name = _('Ushlab qolish')
#         verbose_name_plural = _('Ushlab qolishlar')
#
#     def __str__(self):
#         return f"{self.employee.name} - {self.amount} ({self.deduction_date})"
