from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.utils import timezone

from employer.models.mdoels2 import OrderModels
from employer.models.models import Branch, Employees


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


class Income(models.Model):
    """
    Kirim modeli - kassaga tushadigan mablag'larni hisobga oladi.
    Har bir kirim alohida hisobga olinadi va individual tarzda chiqim qilinadi.
    """
    INCOME_TYPES = [
        ('ORDER_PAYMENT', 'Buyurtma to\'lovi'),  # Buyurtma uchun to'lov
        ('INVESTMENT', 'Investitsiya'),  # Investitsiya
        ('LOAN', 'Kredit/Qarz'),  # Kredit yoki qarz
        ('RETURN', 'Qaytarilgan tovar'),  # Qaytarilgan tovar uchun
        ('SALARY', 'Ish haqqi'),  # Ish haqqi uchun
        ('TRANSPORT', 'Transport'),  # Transport uchun
        ('BONUS', 'Bonuslar'),  # Bonuslar uchun
        ('UTILITIES', 'Kommunal to\'lovlar'),  # Kommunal to'lovlar
        ('FOOD', 'Oziq-ovqat'),  # Oziq-ovqat uchun
        ('OFFICE', 'Ofis harajatlari'),  # Ofis harajatlari
        ('HYGIENE', 'Sanitar-gigiyenik vositalar'),  # Gigiyenik vositalar
        ('IT', 'IT va internet'),  # IT va internet
        ('DEBT_PAYMENT', 'Qarzlarni yopish'),  # Qarzlarni yopish
        ('KITCHEN_DEBT', 'Oshxona qarzi'),  # Oshxona qarzi
        ('WAREHOUSE_DEBT', 'Ombor qarzi'),  # Ombor qarzi
        ('MODEL_MATERIALS', 'Material va mahsulotlar uchun'),  # Model materiallari
        ('OTHER', 'Boshqa'),  # Boshqa maqsadlar
    ]

    CURRENCY_CHOICES = [
        ('UZS', 'So\'m'),
        ('USD', 'Dollar')
    ]

    # Asosiy ma'lumotlar
    income_type = models.CharField(max_length=30, choices=INCOME_TYPES, verbose_name="Kirim turi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='UZS', verbose_name="Valyuta")
    uzs_equivalent = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="So'mdagi qiymati")
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                        verbose_name="Valyuta kursi")

    # Bog'lanishlar
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="Filial", related_name="incomes")
    order = models.ForeignKey(OrderModels, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Buyurtma")

    # Qo'shimcha ma'lumotlar
    income_date = models.DateField(verbose_name="Kirim sanasi")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")
    reference_number = models.CharField(max_length=50, blank=True, null=True, verbose_name="Hujjat raqami")

    # Qolgan summa hisobi - bu maydon har bir kirimning qancha qismi ishlatilganini kuzatish uchun
    remaining_amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Qolgan summa")
    is_fully_spent = models.BooleanField(default=False, verbose_name="To'liq sarflangan")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_incomes',
                                   verbose_name="Yaratgan")
    updated_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='updated_incomes', null=True,
                                   blank=True, verbose_name="Yangilagan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Yangi kirim yaratilganda
        if not self.pk:
            # Valyutaga qarab remaining_amount ni to'g'ri o'rnatish
            if self.currency == 'USD':
                # Dollar kirim uchun qolgan summa dollar miqdori bilan bir xil
                self.remaining_amount = self.amount
            else:
                # So'm kirim uchun qolgan summa so'm miqdori bilan bir xil
                self.remaining_amount = self.amount

            # Reference number yaratish
            if not self.reference_number:
                # Kirim turidan prefix olish
                income_type_prefix = self.income_type[:3].upper()

                # Sanadan foydalanib reference number yaratish
                date_str = self.income_date.strftime('%Y%m%d')

                # Shu kundagi ayni turdagi kirimlar sonini hisoblash
                count = Income.objects.filter(
                    income_type=self.income_type,
                    income_date=self.income_date,
                ).count() + 1

                # Reference number formati: [TUR_PREFIX]-[SANA]-[TARTIB]
                self.reference_number = f"{income_type_prefix}-{date_str}-{count:04d}"

        # Agar USD dollar bo'lsa va uzs_equivalent kiritilmagan bo'lsa
        if self.currency == 'USD' and not self.uzs_equivalent:
            # Kursni tekshiramiz
            if not self.exchange_rate:
                raise ValueError("USD kirim uchun valyuta kursi kiritilishi shart")
            self.uzs_equivalent = self.amount * self.exchange_rate

        # Qolgan summa 0 bo'lsa, to'liq sarflangan deb belgilaymiz
        if self.remaining_amount <= 0:
            self.is_fully_spent = True
        else:
            self.is_fully_spent = False

        super().save(*args, **kwargs)

    def get_total_expenses(self):
        """Bu kirimdan qilingan barcha harajatlar summasi"""
        # So'mdagi to'lovlar uchun
        uzs_expenses = Expense.objects.filter(
            income_source=self,
            currency='UZS'
        ).aggregate(total=Sum('uzs_equivalent'))['total'] or 0

        # Dollar to'lovlar uchun dollar miqdorini hisoblash
        usd_expenses = Expense.objects.filter(
            income_source=self,
            currency='USD'
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Agar kirim dollarda bo'lsa, dollardagi xarajatlar miqdorini qaytaramiz
        if self.currency == 'USD':
            return usd_expenses

        # Agar kirim so'mda bo'lsa, so'mdagi xarajatlar miqdorini qaytaramiz
        return uzs_expenses

    def update_remaining_amount(self):
        """Qolgan summani yangilaydi"""
        # Kirim valyutasiga qarab qolgan summani hisoblash
        if self.currency == 'USD':
            # Dollar kirim uchun, dollar xarajatlarni hisoblaymiz
            total_expenses_usd = Expense.objects.filter(
                income_source=self,
                currency='USD'
            ).aggregate(total=Sum('amount'))['total'] or 0

            self.remaining_amount = self.amount - total_expenses_usd
        else:
            # So'm kirim uchun, so'm xarajatlarni hisoblaymiz
            total_expenses_uzs = Expense.objects.filter(
                income_source=self,
                currency='UZS'
            ).aggregate(total=Sum('uzs_equivalent'))['total'] or 0

            self.remaining_amount = self.amount - total_expenses_uzs

        if self.remaining_amount <= 0:
            self.is_fully_spent = True
        else:
            self.is_fully_spent = False

        self.save(update_fields=['remaining_amount', 'is_fully_spent'])

    def __str__(self):
        income_type_display = dict(self.INCOME_TYPES).get(self.income_type)
        return f"{income_type_display} - {self.amount} {self.currency} - {self.income_date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = 'incomes'
        verbose_name = 'Kirim'
        verbose_name_plural = 'Kirimlar'
        ordering = ['-income_date']


class AvailableFunds(models.Model):
    """
    Mavjud mablag'lar - Har bir kirim uchun qolgan mablag'lar hisobi.
    Bu model faqat ma'lumot uchun, haqiqiy hisob-kitob Income modelida saqlanadi.
    """
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="Filial")

    # Umumiy ma'lumotlar
    total_income_uzs = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Jami kirim (so'm)")
    total_income_usd = models.DecimalField(max_digits=15, decimal_places=2, default=0,
                                           verbose_name="Jami kirim (dollar)")

    remaining_uzs = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Qolgan so'm")
    remaining_usd = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="Qolgan dollar")

    # Oxirgi yangilanish
    last_updated = models.DateTimeField(auto_now=True, verbose_name="Oxirgi yangilanish")

    def update_funds(self):
        """Mavjud mablag'larni yangilaydi"""
        # Valyuta bo'yicha kirim va chiqimlarni alohida hisoblash
        incomes_uzs = Income.objects.filter(branch=self.branch, currency='UZS')
        incomes_usd = Income.objects.filter(branch=self.branch, currency='USD')

        # Jami kirimlar
        self.total_income_uzs = incomes_uzs.aggregate(total=Sum('amount'))['total'] or 0
        self.total_income_usd = incomes_usd.aggregate(total=Sum('amount'))['total'] or 0

        # Qolgan mablag'larni valyuta bo'yicha hisoblash

        # UZS uchun qolgan mablag'lar - faqat UZS xarajatlarni hisobga olish
        uzs_expenses = Expense.objects.filter(
            branch=self.branch,
            currency='UZS',
            income_source__currency='UZS'
        ).aggregate(total=Sum('amount'))['total'] or 0

        self.remaining_uzs = self.total_income_uzs - uzs_expenses

        # USD uchun qolgan mablag'lar - faqat USD xarajatlarni hisobga olish
        usd_expenses = Expense.objects.filter(
            branch=self.branch,
            currency='USD',
            income_source__currency='USD'
        ).aggregate(total=Sum('amount'))['total'] or 0

        self.remaining_usd = self.total_income_usd - usd_expenses

        self.save()

    def __str__(self):
        return f"{self.branch.name} - Qolgan: {self.remaining_uzs} so'm, {self.remaining_usd} dollar"

    class Meta:
        db_table = 'available_funds'
        verbose_name = 'Mavjud mablag\''
        verbose_name_plural = 'Mavjud mablag\'lar'


class IncomeTracking(models.Model):
    """
    Kirim kuzatuvi - kirimlarning qanday sarflanayotganini kuzatish
    """
    EXPENSE_TYPES = [
        ('SALARY', 'Ish haqqi'),  # Ishchilar maoshi
        ('TRANSPORT', 'Transport'),  # Transport harajatlari
        ('BONUS', 'Bonuslar'),  # Bonuslar
        ('BENEFITS', 'Imtiyozlar'),  # Imtiyozlar
        ('ADDITIONAL_DEBT', 'Qo\'shimcha qarz'),  # Qo'shimcha qarz
        ('UTILITIES', 'Kommunal to\'lovlar'),  # Kommunal to'lovlar
        ('FOOD', 'Oziq-ovqat'),  # Oziq-ovqat
        ('OFFICE', 'Ofis harajatlari'),  # Ofis harajatlari
        ('HYGIENE', 'Sanitar-gigiyenik vositalar'),  # Gigiyenik vositalar
        ('IT', 'IT va internet'),  # IT va internet
        ('DEBT_PAYMENT', 'Qarzlarni yopish'),  # Qarzlarni yopish
        ('KITCHEN_DEBT', 'Oshxona qarzi'),  # Oshxona qarzi
        ('WAREHOUSE_DEBT', 'Ombor qarzi'),  # Ombor qarzi
        ('MODEL_MATERIALS', 'Model uchun materiallar'),  # Model materiallari
        ('UNEXPECTED', 'Kutilmagan harajatlar'),  # Kutilmagan harajatlar
        ('OTHER', 'Boshqa'),  # Boshqa
    ]

    # Asosiy ma'lumotlar
    income = models.ForeignKey(Income, on_delete=models.CASCADE, related_name='tracking', verbose_name="Kirim")
    expense_type = models.CharField(max_length=30, choices=EXPENSE_TYPES, verbose_name="Chiqim turi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    expense_date = models.DateField(verbose_name="Chiqim sanasi")

    # Qo'shimcha ma'lumotlar
    expense = models.ForeignKey('Expense', on_delete=models.CASCADE, related_name='income_tracks', null=True,
                                verbose_name="Chiqim")
    recipient = models.CharField(max_length=200, blank=True, null=True, verbose_name="Oluvchi")
    reference_number = models.CharField(max_length=50, blank=True, null=True, verbose_name="Hujjat raqami")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan")
    updated_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='updated_tracking', null=True,
                                   blank=True, verbose_name="Yangilagan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        expense_type_display = dict(self.EXPENSE_TYPES).get(self.expense_type)
        return f"{self.income} - {expense_type_display} - {self.amount} - {self.expense_date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = 'income_tracking'
        verbose_name = 'Kirim kuzatuvi'
        verbose_name_plural = 'Kirim kuzatuvlari'
        ordering = ['-expense_date']


# class UpcomingIncome(models.Model):
#     """
#     Kutilayotgan kirimlar
#     """
#     INCOME_TYPES = Income.INCOME_TYPES
#     CURRENCY_CHOICES = Income.CURRENCY_CHOICES
#
#     income_type = models.CharField(max_length=30, choices=INCOME_TYPES, verbose_name="Kirim turi")
#     amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
#     currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='UZS', verbose_name="Valyuta")
#     expected_date = models.DateField(verbose_name="Kutilayotgan sana")
#
#     # Bog'lanishlar
#     branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="Filial")
#     order = models.ForeignKey(OrderModels, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Buyurtma")
#
#     # Qo'shimcha ma'lumotlar
#     description = models.TextField(blank=True, null=True, verbose_name="Izoh")
#     is_received = models.BooleanField(default=False, verbose_name="Qabul qilingan")
#     actual_income = models.ForeignKey(Income, on_delete=models.SET_NULL, null=True, blank=True,
#                                       verbose_name="Haqiqiy kirim")
#
#     # Audit maydoni
#     created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan")
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def mark_as_received(self, income):
#         """Kirim qabul qilinganligi belgilanadi"""
#         self.is_received = True
#         self.actual_income = income
#         self.save()
#
#     def __str__(self):
#         income_type_display = dict(self.INCOME_TYPES).get(self.income_type)
#         received = "Qabul qilingan" if self.is_received else "Kutilmoqda"
#         return f"{income_type_display} - {self.amount} {self.currency} - {self.expected_date} - {received}"
#
#     class Meta:
#         db_table = 'upcoming_incomes'
#         verbose_name = 'Kutilayotgan kirim'
#         verbose_name_plural = 'Kutilayotgan kirimlar'
#         ordering = ['expected_date']


class Expense(models.Model):
    """
    Chiqim modeli - kassadan chiqadigan mablag'larni hisobga oladi.
    """
    EXPENSE_TYPES = [
        ('SALARY', 'Ish haqqi'),  # Ishchilar maoshi
        ('ADVANCE', 'Avans'),  # Avans to'lovi
        ('TRANSPORT', 'Transport'),  # Transport harajatlari 1
        ('BONUS', 'Bonuslar'),  # Bonuslar
        ('BENEFITS', 'Imtiyozlar'),  # Imtiyozlar
        ('LOAN', 'Qarz berish'),  # Hodimga qarz berish
        ('LOAN_REPAYMENT', 'Qarz qaytarish'),  # Qarzni qaytarish
        ('UTILITIES', 'Kommunal to\'lovlar'),  # Kommunal to'lovlar 1
        ('FOOD', 'Oziq-ovqat'),  # Oziq-ovqat 1
        ('OFFICE', 'Ofis harajatlari'),  # Ofis harajatlari 1
        ('HYGIENE', 'Sanitar-gigiyenik vositalar'),  # Gigiyenik vositalar 1
        ('IT', 'IT va internet'),  # IT va internet 1
        ('KITCHEN_DEBT', 'Oshxona qarzi'),  # Oshxona qarzi 1
        ('WAREHOUSE_DEBT', 'Ombor qarzi'),  # Ombor qarzi   1
        ('MODEL_MATERIALS', 'Model uchun materiallar'),  # Model materiallari 1
        ('UNEXPECTED', 'Kutilmagan harajatlar'),  # Kutilmagan harajatlar 1
        ('TRANSFER', 'Boshqa shaxsga o\'tkazma'),  # Boshqa shaxsga o'tkazma
        ('OTHER', 'Boshqa'),  # Boshqa 1
    ]

    CURRENCY_CHOICES = [
        ('UZS', 'So\'m'),
        ('USD', 'Dollar')
    ]

    # Asosiy ma'lumotlar
    expense_type = models.CharField(max_length=30, choices=EXPENSE_TYPES, verbose_name="Chiqim turi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default='UZS', verbose_name="Valyuta")
    uzs_equivalent = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="So'mdagi qiymati")
    exchange_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                        verbose_name="Valyuta kursi")

    # Bog'lanishlar
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="Filial")
    income_source = models.ForeignKey(Income, on_delete=models.PROTECT, related_name='expenses',
                                      verbose_name="Kirim manbasi")
    order_model = models.ForeignKey(OrderModels, on_delete=models.SET_NULL, null=True, blank=True,
                                    verbose_name="Buyurtma model")
    recipient_employee = models.ForeignKey(Employees, on_delete=models.PROTECT, null=True, blank=True,
                                           related_name='received_expenses', verbose_name="Oluvchi xodim")

    # Qo'shimcha ma'lumotlar
    expense_date = models.DateField(verbose_name="Chiqim sanasi")
    recipient = models.CharField(max_length=200, blank=True, null=True, verbose_name="Oluvchi (xodim bo'lmasa)")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")
    reference_number = models.CharField(max_length=100, blank=True, null=True, verbose_name="Hujjat raqami")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_expenses',
                                   verbose_name="Yaratgan")
    approved_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='approved_expenses', null=True,
                                    blank=True, verbose_name="Tasdiqlagan")
    updated_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='updated_expenses', null=True,
                                   blank=True, verbose_name="Yangilagan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Agar USD dollar bo'lsa va uzs_equivalent kiritilmagan bo'lsa
        if self.currency == 'USD' and not self.uzs_equivalent:
            # Kursni tekshiramiz
            if not self.exchange_rate:
                raise ValueError("USD chiqim uchun valyuta kursi kiritilishi shart")
            self.uzs_equivalent = self.amount * self.exchange_rate

        # Kirim manbada yetarli mablag' borligini tekshirish
        # if not self.pk:  # Yangi yozuv uchun
        #     if self.income_source.remaining_amount < self.uzs_equivalent:
        #         raise ValueError(
        #             f"Kirim manbada yetarli mablag' yo'q: Mavjud {self.income_source.remaining_amount}, Kerak {self.uzs_equivalent}")

        # Order model hisobidan chiqim qilinsa
        # if self.order_model and (self.expense_type in ['SALARY', 'ADVANCE', 'TRANSPORT', 'BONUS']):
        #     self.order_model.deduct_payment(self.uzs_equivalent)
        if not self.reference_number:
            # Kirim turidan prefix olish
            income_type_prefix = self.expense_type[:3].upper()

            # Sanadan foydalanib reference number yaratish
            date_str = self.expense_date.strftime('%Y%m%d')

            # Shu kundagi ayni turdagi kirimlar sonini hisoblash

            count = Expense.objects.filter(
                branch_id=self.branch_id,
                expense_type=self.expense_type,
                expense_date=self.expense_date,
            ).count() + 1

            # Reference number formati: [TUR_PREFIX]-[SANA]-[TARTIB]
            self.reference_number = f"{income_type_prefix}-{date_str}-{count:04d}"
        # Avval saqlaymiz
        super().save(*args, **kwargs)

        # # Kirim manbaning qolgan summasini yangilaymiz
        # self.income_source.remaining_amount -= self.uzs_equivalent
        # if self.income_source.remaining_amount <= 0:
        #     self.income_source.is_fully_spent = True
        # self.income_source.save(update_fields=['remaining_amount', 'is_fully_spent'])

        # Kirim kuzatuvi yozuvini yaratamiz
        IncomeTracking.objects.create(
            income=self.income_source,
            expense=self,
            expense_type=self.expense_type,
            amount=self.uzs_equivalent,
            expense_date=self.expense_date,
            recipient=self.recipient or (self.recipient_employee.name if self.recipient_employee else None),
            reference_number=self.reference_number,
            description=self.description,
            created_by=self.created_by
        )

    def __str__(self):
        expense_type_display = dict(self.EXPENSE_TYPES).get(self.expense_type)
        recipient_name = self.recipient or (self.recipient_employee.name if self.recipient_employee else "")
        return f"{expense_type_display} - {self.amount} {self.currency} - {recipient_name} - {self.expense_date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = 'expenses'
        verbose_name = 'Chiqim'
        verbose_name_plural = 'Chiqimlar'
        ordering = ['-expense_date']


class SalaryPayment(models.Model):
    """
    Maosh to'lovlari - ishchilarga maosh to'lash
    """
    PAYMENT_TYPES = [
        ('SALARY', 'Maosh'),
        ('ADVANCE', 'Avans'),
        ('BONUS', 'Bonus')
    ]

    PAYMENT_PERIOD_TYPES = [
        ('MONTHLY', 'Oylik'),
        ('WEEKLY', 'Haftalik'),
        ('DAILY', 'Kunlik'),
        ('CUSTOM', 'Maxsus davr')
    ]

    # Asosiy ma'lumotlar
    employee = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Xodim")
    payment_type = models.CharField(max_length=20, choices=PAYMENT_TYPES, default='SALARY', verbose_name="To'lov turi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")

    # Davr ma'lumotlari
    period_type = models.CharField(max_length=20, choices=PAYMENT_PERIOD_TYPES, default='MONTHLY',
                                   verbose_name="Davr turi")
    period_start = models.DateField(null=True, blank=True, verbose_name="Davr boshlanishi")
    period_end = models.DateField(null=True, blank=True, verbose_name="Davr oxiri")
    month = models.IntegerField(null=True, blank=True, verbose_name="Oy (raqam)")
    year = models.IntegerField(null=True, blank=True, verbose_name="Yil")

    # Bog'lanishlar
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name='salary_payment',
                                   verbose_name="Chiqim",null=True,blank=True)
    order_model = models.ForeignKey(OrderModels, on_delete=models.SET_NULL, null=True, blank=True,
                                    verbose_name="Buyurtma model")

    # Qo'shimcha ma'lumotlar
    payment_date = models.DateTimeField(verbose_name="To'lov sanasi")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_salary_payments',
                                   verbose_name="Yaratgan")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        payment_type_display = dict(self.PAYMENT_TYPES).get(self.payment_type)
        if self.period_type == 'MONTHLY' and self.month and self.year:
            period_info = f"{self.month}-oy, {self.year}"
        elif self.period_start and self.period_end:
            period_info = f"{self.period_start} - {self.period_end}"
        else:
            period_info = "Davr ko'rsatilmagan"

        return f"{self.employee.name} - {payment_type_display} - {self.amount} so'm - {period_info}"

    class Meta:
        db_table = 'salary_payments'
        verbose_name = 'Maosh to\'lovi'
        verbose_name_plural = 'Maosh to\'lovlari'
        ordering = ['-payment_date']


class SalaryPaymentDetail(models.Model):
    """
    Maosh to'lovi tafsilotlari - Salary modeli bilan bog'lanish
    """
    salary_payment = models.ForeignKey(SalaryPayment, on_delete=models.CASCADE, related_name='details',
                                       verbose_name="Maosh to'lovi")
    salary = models.ForeignKey(Salary, on_delete=models.PROTECT, verbose_name="Kunlik maosh")
    paid_amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="To'langan miqdor")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan")
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        # Kunlik maoshning to'langan miqdorini yangilaymiz
        self.salary.paid = True
        self.salary.save()

    def __str__(self):
        return f"{self.salary_payment} - {self.salary} - {self.paid_amount} so'm"

    class Meta:
        db_table = 'salary_payment_details'
        verbose_name = 'Maosh to\'lovi tafsiloti'
        verbose_name_plural = 'Maosh to\'lovi tafsilotlari'


class EmployeeAdvance(models.Model):
    """
    Xodim avanslari - avans to'lovlarini saqlash uchun
    """
    ADVANCE_TYPES = [
        ('MONTH', 'Oy uchun'),  # Ma'lum oy uchun
        ('PERIOD', 'Davr uchun'),  # Ma'lum davr uchun
        ('GENERAL', 'Umumiy'),  # Umumiy avans
    ]

    # Asosiy ma'lumotlar
    employee = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Xodim")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    advance_type = models.CharField(max_length=20, choices=ADVANCE_TYPES, default='GENERAL', verbose_name="Avans turi")

    # Davr ma'lumotlari
    month = models.IntegerField(null=True, blank=True, verbose_name="Oy (raqam)")
    year = models.IntegerField(null=True, blank=True, verbose_name="Yil")
    period_start = models.DateField(null=True, blank=True, verbose_name="Davr boshlanishi")
    period_end = models.DateField(null=True, blank=True, verbose_name="Davr oxiri")

    # Bog'lanishlar
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name='employee_advance',
                                   verbose_name="Chiqim")
    order_model = models.ForeignKey(OrderModels, on_delete=models.SET_NULL, null=True, blank=True,
                                    verbose_name="Buyurtma model")

    # Qo'shimcha ma'lumotlar
    advance_date = models.DateTimeField(verbose_name="Avans sanasi")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")
    is_deducted = models.BooleanField(default=False, verbose_name="Maoshdan ushlab qolingan")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_advances',
                                   verbose_name="Yaratgan")
    target_payment_period = models.CharField(max_length=50, blank=True,
                                             help_text="Taxminiy ushlab qolish davri (misol: 'Yanvar 2025')")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        if self.advance_type == 'MONTH' and self.month and self.year:
            period_info = f"{self.month}-oy, {self.year} uchun"
        elif self.advance_type == 'PERIOD' and self.period_start and self.period_end:
            period_info = f"{self.period_start} - {self.period_end} davri uchun"
        else:
            period_info = "Umumiy"

        return f"{self.employee.name} - Avans - {self.amount} so'm - {period_info}"

    class Meta:
        db_table = 'employee_advances'
        verbose_name = 'Xodim avansi'
        verbose_name_plural = 'Xodim avanslari'
        ordering = ['-advance_date']


class EmployeeTransportAllowance(models.Model):
    """
    Xodim transport to'lovi - kunlik transport harajatlari
    """
    # Asosiy ma'lumotlar
    employee = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Xodim")
    date = models.DateField(verbose_name="Sana")
    amount = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Miqdor")
    is_paid = models.BooleanField(default=False, verbose_name="To'langan")

    # Bog'lanishlar
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, null=True, blank=True,
                                related_name='transport_allowances', verbose_name="Chiqim")

    # Qo'shimcha ma'lumotlar
    route = models.CharField(max_length=200, blank=True, null=True, verbose_name="Yo'nalish")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan",
                                   related_name='transport_createdby')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        paid_status = "To'langan" if self.is_paid else "To'lanmagan"
        return f"{self.employee.name} - Transport - {self.date} - {self.amount} so'm - {paid_status}"

    class Meta:
        db_table = 'employee_transport_allowances'
        verbose_name = 'Xodim transport to\'lovi'
        verbose_name_plural = 'Xodim transport to\'lovlari'
        unique_together = ['employee', 'date']


class EmployeeLoan(models.Model):
    """
    Xodim qarzlari - qarz berish va undirish
    """
    LOAN_STATUS = [
        ('ACTIVE', 'Faol'),
        ('PARTIALLY_PAID', 'Qisman to\'langan'),
        ('PAID', 'To\'langan'),
        ('CANCELLED', 'Bekor qilingan')
    ]

    REPAYMENT_METHODS = [
        ('SALARY_DEDUCTION', 'Oylikdan ushlab qolish'),
        ('CASH_PAYMENT', 'Kassaga to\'g\'ridan-to\'g\'ri to\'lash')
    ]

    # Asosiy ma'lumotlar
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT, verbose_name="Xodim")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    status = models.CharField(max_length=20, choices=LOAN_STATUS, default='ACTIVE', verbose_name="Holati")
    repayment_method = models.CharField(max_length=30, choices=REPAYMENT_METHODS, default='CASH_PAYMENT',
                                        verbose_name="Qaytarish usuli")

    # Bog'lanishlar
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name='employee_loan',
                                   verbose_name="Chiqim")

    # Qo'shimcha ma'lumotlar
    loan_date = models.DateTimeField(verbose_name="Qarz berish sanasi")
    due_date = models.DateField(null=True, blank=True, verbose_name="Qaytarish sanasi")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")
    paid_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name="To'langan miqdor")
    remaining_amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Qolgan miqdor")

    # Audit maydoni
    created_by = models.ForeignKey('Employees', on_delete=models.PROTECT, related_name='created_loans',
                                   verbose_name="Yaratgan")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Yangi yozuv uchun
        if not self.pk:
            self.remaining_amount = self.amount

        # Status yangilash
        if self.remaining_amount <= 0:
            self.status = 'PAID'
        elif self.paid_amount > 0:
            self.status = 'PARTIALLY_PAID'

        super().save(*args, **kwargs)

    def add_payment(self, amount, income=None, description=None, created_by=None):
        """Qarz to'lovini qo'shish"""
        if amount > self.remaining_amount:
            raise ValueError(f"To'lov miqdori ({amount}) qolgan qarzdan ({self.remaining_amount}) oshib ketdi")

        # To'lovni saqlash
        payment = LoanRepayment.objects.create(
            loan=self,
            amount=amount,
            payment_date=timezone.now(),
            description=description or "Qarz to'lovi",
            income=income,
            created_by=created_by
        )

        # Qarz ma'lumotlarini yangilash
        self.paid_amount += amount
        self.remaining_amount -= amount
        self.save()

        return payment

    def get_status_display(self):
        status_map = {
            'ACTIVE': 'Faol',
            'PARTIALLY_PAID': 'Qisman to\'langan',
            'PAID': 'To\'langan',
            'CANCELLED': 'Bekor qilingan'
        }
        return status_map.get(self.status, self.status)

    def __str__(self):
        status_display = dict(self.LOAN_STATUS).get(self.status)
        return f"{self.employee.name} - Qarz - {self.amount} so'm - {self.paid_amount} to'langan - {status_display}"

    class Meta:
        db_table = 'employee_loans'
        verbose_name = 'Xodim qarzi'
        verbose_name_plural = 'Xodim qarzlari'
        ordering = ['-loan_date']


class LoanRepayment(models.Model):
    """
    Qarz to'lovlari - xodim qarzini qaytarish uchun
    """
    PAYMENT_TYPES = [
        ('CASH_PAYMENT', 'Kassaga to\'g\'ridan-to\'g\'ri to\'lash'),
        ('SALARY_DEDUCTION', 'Oylikdan ushlab qolish')
    ]
    # Asosiy ma'lumotlar
    loan = models.ForeignKey(EmployeeLoan, on_delete=models.CASCADE, related_name='repayments', verbose_name="Qarz")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    payment_type = models.CharField(max_length=30, choices=PAYMENT_TYPES, default='CASH_PAYMENT',
                                    verbose_name="To'lov usuli")

    # Qo'shimcha ma'lumotlar
    payment_date = models.DateTimeField(verbose_name="To'lov sanasi")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Bog'lanishlar
    income = models.ForeignKey(Income, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='loan_repayments', verbose_name="Kirim")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.loan.employee.name} - Qarz to'lovi - {self.amount} so'm - {self.payment_date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = 'loan_repayments'
        verbose_name = 'Qarz to\'lovi'
        verbose_name_plural = 'Qarz to\'lovlari'
        ordering = ['-payment_date']


class TransferToEmployee(models.Model):
    """
    Xodimga o'tkazma - CEO hodimidan guruh boshlig'iga o'tkazma
    """
    # Asosiy ma'lumotlar
    sender = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='sent_transfers',
                               verbose_name="Jo'natuvchi")
    recipient = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='received_transfer',
                                  verbose_name="Qabul qiluvchi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")

    # Bog'lanishlar
    expense = models.OneToOneField(Expense, on_delete=models.CASCADE, related_name='transfer', verbose_name="Chiqim")

    # Qo'shimcha ma'lumotlar
    transfer_date = models.DateTimeField(verbose_name="O'tkazma sanasi")
    purpose = models.CharField(max_length=200, verbose_name="Maqsad")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")
    is_distributed = models.BooleanField(default=False, verbose_name="Taqsimlangan")
    distributed_amount = models.DecimalField(max_digits=15, decimal_places=2, default=0,
                                             verbose_name="Taqsimlangan miqdor")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_transfers',
                                   verbose_name="Yaratgan")
    approved_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='approved_transfers', null=True,
                                    blank=True, verbose_name="Tasdiqlagan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'transfers_to_employees'
        verbose_name = 'Xodimga o\'tkazma'
        verbose_name_plural = 'Xodimga o\'tkazmalar'
        ordering = ['-transfer_date']


class TransferDistribution(models.Model):
    """
    O'tkazma taqsimoti - guruh boshlig'i o'tkazmani boshqa hodimlar o'rtasida taqsimlaydi
    """
    # Asosiy ma'lumotlar
    transfer = models.ForeignKey(TransferToEmployee, on_delete=models.CASCADE, related_name='distributions',
                                 verbose_name="O'tkazma")
    recipient = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Oluvchi",
                                  related_name='transfer_employer')
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")

    # Qo'shimcha ma'lumotlar
    distribution_date = models.DateTimeField(default=timezone.now, verbose_name="Taqsimlash sanasi")
    purpose = models.CharField(max_length=200, verbose_name="Maqsad")
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Yaratgan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Qolgan miqdorni tekshirish
        if not self.pk:  # Yangi yozuv uchun
            total_distributed = self.transfer.distributions.aggregate(total=Sum('amount'))['total'] or 0
            remaining = self.transfer.amount - total_distributed

            if self.amount > remaining:
                raise ValueError(f"Taqsimlanadigan miqdor ({self.amount}) qolgan miqdordan ({remaining}) oshib ketdi")

        super().save(*args, **kwargs)

        # O'tkazma ma'lumotlarini yangilash
        # self.transfer.update_distribution()

    def __str__(self):
        return f"{self.transfer} -> {self.recipient.name} - {self.amount} so'm - {self.purpose}"

    class Meta:
        db_table = 'transfer_distributions'
        verbose_name = 'O\'tkazma taqsimoti'
        verbose_name_plural = 'O\'tkazma taqsimotlari'
        ordering = ['-distribution_date']


class ExpensecHistory(models.Model):
    """
    Chiqim tarixi - barcha chiqimlar tarixini saqlaydi
    """
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name='history', verbose_name="Chiqim")
    action = models.CharField(max_length=50, verbose_name="Harakat")
    action_date = models.DateTimeField(auto_now_add=True, verbose_name="Harakat sanasi")
    description = models.TextField(verbose_name="Izoh")
    performed_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Amalga oshirgan")

    def __str__(self):
        return f"{self.expense} - {self.action} - {self.action_date.strftime('%d.%m.%Y %H:%M')}"

    class Meta:
        db_table = 'expense_history'
        verbose_name = 'Chiqim tarixi'
        verbose_name_plural = 'Chiqim tarixi'
        ordering = ['-action_date']


class OrderModelBalance(models.Model):
    """
    OrderModel uchun balans hisobi - har bir model bo'yicha ajratilgan pul va qolgan mablag'
    """
    order_model = models.OneToOneField(OrderModels, on_delete=models.CASCADE, related_name='balance',
                                       verbose_name="Buyurtma modeli")
    initial_budget = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Boshlang'ich budjet")
    remaining_balance = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Qolgan balans")
    last_updated = models.DateTimeField(auto_now=True, verbose_name="Oxirgi yangilanish")

    def __str__(self):
        return f"{self.order_model} - Qolgan: {self.remaining_balance} so'm"

    def save(self, *args, **kwargs):
        # Yangi yozuv uchun
        if not self.pk:
            # OrderModel rasxodidan boshlang'ich budjetni hisoblaymiz
            self.initial_budget = float(self.order_model.rasxod * self.order_model.order.quantity)
            self.remaining_balance = self.initial_budget

        super().save(*args, **kwargs)

    def update_balance(self):
        self.initial_budget = Decimal(self.order_model.rasxod * self.order_model.order.quantity)
        """Balansni yangilash - barcha xarajatlarni hisobga olgan holda"""
        total_expenses = OrderModelSalaryPayment.objects.filter(
            order_model=self.order_model
        ).aggregate(total=Sum('amount'))['total'] or 0

        self.remaining_balance = self.initial_budget - total_expenses
        self.save(update_fields=['remaining_balance'])

    class Meta:
        db_table = 'order_model_balances'
        verbose_name = 'Buyurtma model balansi'
        verbose_name_plural = 'Buyurtma model balanslari'


class OrderModelSalaryPayment(models.Model):
    """
    OrderModel hisobidan maosh va avans to'lovlari
    """
    PAYMENT_TYPES = [
        ('SALARY', 'Maosh'),
        ('ADVANCE', 'Avans'),
    ]

    order_model = models.ForeignKey(OrderModels, on_delete=models.CASCADE, related_name='salary_payments',
                                    verbose_name="Buyurtma modeli")
    payment_type = models.CharField(max_length=20, choices=PAYMENT_TYPES, verbose_name="To'lov turi")
    amount = models.DecimalField(max_digits=15, decimal_places=2, verbose_name="Miqdor")
    payment_date = models.DateField(verbose_name="To'lov sanasi")

    # Bog'lanishlar
    expense = models.ForeignKey('Expense', on_delete=models.CASCADE, related_name='model_salary_payments',
                                verbose_name="Asosiy xarajat")
    employee = models.ForeignKey(Employees, on_delete=models.PROTECT,
                                 verbose_name="Xodim")

    # Qo'shimcha ma'lumotlar
    description = models.TextField(blank=True, null=True, verbose_name="Izoh")

    # Audit maydoni
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='created_model_payments',
                                   verbose_name="Yaratgan")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # Modelda yetarli mablag' borligini tekshirish
        if not self.pk:  # Yangi yozuv uchun
            # Order model balansini olish
            balance, created = OrderModelBalance.objects.get_or_create(
                order_model=self.order_model,
                defaults={
                    'initial_budget': self.order_model.rasxod * self.order_model.order.quantity,
                    'remaining_balance': self.order_model.rasxod * self.order_model.order.quantity
                }
            )

            # Mablag' yetarli emasligini tekshirish
            if balance.remaining_balance < self.amount:
                raise ValueError(
                    f"Modelda yetarli mablag' yo'q: Mavjud {balance.remaining_balance}, Kerak {self.amount}")

        # Yozuvni saqlash
        super().save(*args, **kwargs)

        # Modelning balansini yangilash
        balance = OrderModelBalance.objects.get(order_model=self.order_model)
        balance.update_balance()

    def __str__(self):
        payment_type_display = dict(self.PAYMENT_TYPES).get(self.payment_type)
        return f"{self.order_model} - {self.employee.name} - {payment_type_display} - {self.amount} so'm"

    class Meta:
        db_table = 'order_model_salary_payments'
        verbose_name = 'Model maosh/avans to\'lovi'
        verbose_name_plural = 'Model maosh/avans to\'lovlari'
        ordering = ['-payment_date']



class AdvanceDeduction(models.Model):
    advance = models.ForeignKey('EmployeeAdvance', on_delete=models.CASCADE, related_name='deductions')
    salary_payment = models.ForeignKey('SalaryPayment', on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=15, decimal_places=2)  # Ushlab qolingan summa
    deduction_date = models.DateField()  # Ushlab qolingan sana
    created_by = models.ForeignKey('Employees', on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)



class EmployeeBalance(models.Model):
    """
    Employee balance tracking model - keeps track of employee's financial status

    The model maintains a single balance record for each employee showing:
    - Total earned: All salary amounts earned through daily work
    - Total paid: All payments made to the employee (advances + salary payments)
    - Current balance: The difference (Total earned - Total paid)
    """
    employee = models.OneToOneField(Employees, on_delete=models.PROTECT, related_name='balance')
    total_earned = models.DecimalField(max_digits=15, decimal_places=2, default=0,
                                       verbose_name="Total earned amount")
    total_paid = models.DecimalField(max_digits=15, decimal_places=2, default=0,
                                     verbose_name="Total paid amount")
    current_balance = models.DecimalField(max_digits=15, decimal_places=2, default=0,
                                          verbose_name="Current balance")
    last_updated = models.DateTimeField(auto_now=True)

    def update_balance(self):
        """Update the current balance based on earnings and payments"""
        # Calculate total earned from daily salary records
        total_earned = Salary.objects.filter(
            employee=self.employee
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Calculate total paid (advances + salary payments)
        total_advances = SalaryPayment.objects.filter(
            employee=self.employee,
            payment_type='ADVANCE'
        ).aggregate(total=Sum('amount'))['total'] or 0

        total_salary = SalaryPayment.objects.filter(
            employee=self.employee,
            payment_type='SALARY'
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Update the fields
        self.total_earned = total_earned
        self.total_paid = total_advances + total_salary
        self.current_balance = self.total_earned - self.total_paid
        self.save()

    def __str__(self):
        return f"{self.employee.name}: Balance = {self.current_balance} ({self.total_earned} earned, {self.total_paid} paid)"

    class Meta:
        db_table = 'employee_balance'
        verbose_name = 'Employee Balance'
        verbose_name_plural = 'Employee Balances'

