from django.db import models
from django.db.models import Sum

from employer.models.models import Branch, Employees


class Month(models.Model):
    """Oylar ro'yxati"""
    MONTH_CHOICES = [
        (1, "Yanvar"), (2, "Fevral"), (3, "Mart"), (4, "Aprel"),
        (5, "May"), (6, "Iyun"), (7, "Iyul"), (8, "Avgust"),
        (9, "Sentyabr"), (10, "Oktyabr"), (11, "Noyabr"), (12, "Dekabr")
    ]

    year = models.PositiveIntegerField("Yil")
    month = models.PositiveIntegerField("Oy", choices=MONTH_CHOICES)
    is_closed = models.BooleanField("Yopilgan", default=False,
                                    help_text="Oy yopilgan, o'zgartirishlar mumkin emas")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        month_names = dict(self.MONTH_CHOICES)
        return f"{month_names.get(self.month)} {self.year}"

    def get_transport_count(self):
        """Shu oyda biriktirilgan transportlar soni"""
        return self.transport_monthly.count()

    def get_total_agreed_amount(self):
        """Barcha transportlar uchun kelishilgan umumiy summa"""
        return self.transport_monthly.aggregate(total=Sum('agreed_amount'))['total'] or 0

    def get_total_paid_amount(self):
        """Barcha transportlar uchun to'langan umumiy summa"""
        return self.transport_monthly.aggregate(total=Sum('total_paid'))['total'] or 0

    def get_total_fuel_amount(self):
        """Barcha transportlar uchun benzin uchun umumiy summa"""
        return self.transport_monthly.aggregate(total=Sum('total_fuel'))['total'] or 0

    def get_total_advaced_amount(self):
        return TransportPayment.objects.filter(
            transport_monthly__month=self, payment_type='ADVANCE'
        ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0

    def get_totat_salary(self):
        return TransportPayment.objects.filter(
            transport_monthly__month=self, payment_type='SALARY'
        ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0

    def get_totat_other(self):
        return TransportPayment.objects.filter(
            transport_monthly__month=self, payment_type='OTHER'
        ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0

    class Meta:
        db_table = 'month'
        managed = True
        verbose_name = "Oy"
        verbose_name_plural = "Oylar"
        unique_together = ['year', 'month']
        ordering = ['-year', '-month']
        indexes = [
            models.Index(fields=['year', 'month']),
        ]


class Transport(models.Model):
    """Transportlar ro'yxati"""
    name = models.CharField("Transport turi", max_length=100)
    state_number = models.CharField("Davlat raqami", max_length=20)
    driver_name = models.CharField("Haydovchi ismi", max_length=200)
    phone = models.CharField("Telefon raqami", max_length=100, blank=True, null=True)
    region = models.CharField("Tuman/Yo'nalish", max_length=100)
    capacity = models.PositiveIntegerField("Sig'imi (yo'lovchilar soni)", default=0)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, verbose_name="Filial")
    is_active = models.BooleanField("Faol", default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} - {self.state_number} - {self.driver_name}"

    def get_active_months(self):
        """Transport ishlayotgan faol oylar"""
        return Month.objects.filter(transportmonthly__transport=self, transportmonthly__is_active=True)

    def get_total_earnings(self):
        """Transport barcha vaqtlardagi umumiy daromadi"""
        balance = 0
        for mont in self.transportmonthly_set.all():
            summa = TransportAttendance.objects.filter(transport_monthly=mont, is_present=True).count()
            balance += summa * mont.agreed_amount
            # benzin pulini hisoblash
            oil = TransportAttendance.objects.filter(transport_monthly=mont, is_present=True).aggregate(
                total_fuel=Sum('fuel_amount'))['total_fuel']
            balance += oil
        return balance

    def get_total_paid(self):
        """Transport barcha vaqtlardagi umumiy to'langan summa"""
        return self.transportmonthly_set.aggregate(total=Sum('total_paid'))['total'] or 0

    class Meta:
        db_table = 'transport'
        managed = True
        verbose_name = "Transport"
        verbose_name_plural = "Transportlar"
        indexes = [
            models.Index(fields=['branch']),
            models.Index(fields=['is_active']),
        ]


class TransportMonthly(models.Model):
    """Transportni oyga biriktirish"""
    transport = models.ForeignKey(Transport, on_delete=models.PROTECT, verbose_name="Transport")
    month = models.ForeignKey(Month, on_delete=models.PROTECT, verbose_name="Oy", related_name='transport_monthly')

    agreed_amount = models.DecimalField("Kelishilgan 1 kunlik uchun summa", max_digits=15, decimal_places=2, default=0)
    is_active = models.BooleanField("Faol", default=True)
    total_paid = models.DecimalField("To'langan summa", max_digits=15, decimal_places=2, default=0)
    total_fuel = models.DecimalField("Benzin uchun berilgan", max_digits=15, decimal_places=2, default=0)

    notes = models.TextField("Izohlar", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.transport.driver_name} - {self.month}"

    def get_remaining_amount(self):
        attendance_count = self.transportattendance_set.filter(is_present=True).count()
        total_remain = self.agreed_amount * attendance_count + self.total_paid
        """Qolgan to'lanishi kerak summa"""
        return total_remain

    def get_attendance_days(self):
        """Haydovchi kelgan kunlar soni"""
        return self.transportattendance_set.filter(is_present=True).count()

    def get_payment_count(self):
        """To'lovlar soni"""
        return self.transportpayment_set.count()

    def update_totals(self):
        """To'lovlar va benzin umumiy summalarini yangilash"""
        # To'lovlar
        payments_total = self.transportpayment_set.aggregate(total=Sum('amount'))['total'] or 0
        self.total_paid = payments_total

        # Benzin
        fuel_total = self.transportattendance_set.aggregate(total=Sum('fuel_amount'))['total'] or 0
        self.total_fuel = fuel_total

        self.save()

    class Meta:
        db_table = 'transport_monthly'
        managed = True
        verbose_name = "Transport oylik"
        verbose_name_plural = "Transport oyliklar"
        unique_together = ['transport', 'month']
        ordering = ['-month__year', '-month__month']
        indexes = [
            models.Index(fields=['transport']),
            models.Index(fields=['month']),
            models.Index(fields=['is_active']),
        ]


class TransportAttendance(models.Model):
    """Transport kunlik davomati"""
    transport_monthly = models.ForeignKey(TransportMonthly, on_delete=models.PROTECT, verbose_name="Transport oylik")
    date = models.DateField("Sana")
    is_present = models.BooleanField("Keldi", default=True)
    fuel_amount = models.DecimalField("Benzin summa", max_digits=15, decimal_places=2, default=0)
    notes = models.TextField("Izohlar", blank=True, null=True)
    checked_by = models.ForeignKey(
        Employees, on_delete=models.PROTECT,
        verbose_name="Tekshiruvchi", null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        status = "Keldi" if self.is_present else "Kelmadi"
        return f"{self.transport_monthly.transport.driver_name} - {self.date} - {status}"

    def save(self, *args, **kwargs):
        # Saqlashdan oldin oyning to'g'riligini tekshirish
        date_month = self.date.month
        date_year = self.date.year

        if (self.transport_monthly.month.month != date_month or
                self.transport_monthly.month.year != date_year):
            raise ValueError(f"Sana ({self.date}) oy ma'lumotiga ({self.transport_monthly.month}) mos kelmaydi")

        super().save(*args, **kwargs)

        # Umumiy hisoblarni yangilash - bu trigger orqali avtomatik yangilanadi
        # self.transport_monthly.update_totals()

    class Meta:
        db_table = 'transport_attendance'
        managed = True
        verbose_name = "Transport davomati"
        verbose_name_plural = "Transport davomatlari"
        unique_together = ['transport_monthly', 'date']
        indexes = [
            models.Index(fields=['date']),
            models.Index(fields=['transport_monthly', 'date']),
        ]


class TransportPayment(models.Model):
    """Transport to'lovlari (avans va boshqalar)"""
    PAYMENT_TYPES = [
        ('ADVANCE', 'Avans'),
        ('SALARY', 'Ish haqi'),
        ('OTHER', 'Boshqa'),
    ]

    transport_monthly = models.ForeignKey(TransportMonthly, on_delete=models.PROTECT, verbose_name="Transport oylik")
    amount = models.DecimalField("Summa", max_digits=15, decimal_places=2)
    payment_type = models.CharField("To'lov turi", max_length=20, choices=PAYMENT_TYPES, default='ADVANCE')
    payment_date = models.DateField("To'lov sanasi")
    notes = models.TextField("Izohlar", blank=True, null=True)
    paid_by = models.ForeignKey(
        Employees, on_delete=models.PROTECT,
        verbose_name="To'lovchi", null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.transport_monthly.transport.driver_name} - {self.payment_date} - {self.amount}"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        # To'lov qo'shilganda umumiy sumani yangilash
        # Bu PostgreSQL triggerlar orqali avtomatik ravishda yangilanadi
        # self.transport_monthly.update_totals()

    class Meta:
        db_table = 'transport_payment'
        managed = True
        verbose_name = "Transport to'lovi"
        verbose_name_plural = "Transport to'lovlari"
        indexes = [
            models.Index(fields=['payment_date']),
            models.Index(fields=['payment_type']),
            models.Index(fields=['transport_monthly']),
        ]
