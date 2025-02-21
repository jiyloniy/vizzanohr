from django.db import models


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


class Advance(models.Model):
    """Avanslar"""
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    salary_month = models.DateField()  # Qaysi oylik uchun
    given_date = models.DateField()  # Berilgan sana
    is_paid = models.BooleanField(default=False)  # Berildi/Berilmadi
    is_deducted = models.BooleanField(default=False)  # Oylikdan ushlab qolindimi
    comment = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.amount}"

    class Meta:
        db_table = 'advances'


class Debt(models.Model):
    """Qarzlar"""
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    given_date = models.DateField()  # Berilgan sana
    return_date = models.DateField()  # Qaytarish sanasi
    is_paid = models.BooleanField(default=False)  # Berildi/Berilmadi
    is_returned = models.BooleanField(default=False)  # Qaytarildimi
    comment = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.amount}"

    class Meta:
        db_table = 'debts'


class Bonus(models.Model):
    """Bonuslar"""
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    given_date = models.DateField()
    is_paid = models.BooleanField(default=False)
    comment = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.amount}"

    class Meta:
        db_table = 'bonuses'


class MonthlySalaryReport(models.Model):
    """Oylik yakuniy hisobot"""
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)
    month = models.DateField()

    # Oylik maosh summasi
    salary_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    # Qo'shimcha va ushlanmalar
    bonus_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    advance_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    debt_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    # Yakuniy summa
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    is_paid = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.month.strftime('%Y-%m')}"

    class Meta:
        db_table = 'monthly_salary_reports'
        unique_together = ['employee', 'month']

    def calculate_total(self):
        """Yakuniy summani hisoblash"""
        self.total_amount = (
                self.salary_amount +
                self.bonus_amount -
                self.advance_amount -
                self.debt_amount
        )
        self.save()
