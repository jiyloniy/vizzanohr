from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from employer.api.constants import PymentType, EmployerStatus, EmployerType, ReserveStatus


def validate_not_empty(value):
    if not value or (isinstance(value, str) and value.strip() == ''):
        raise ValidationError(
            _('This field cannot be empty.'),
            code='invalid'
        )


class Company(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'companies'
        managed = True


class Branch(models.Model):
    name = models.CharField(max_length=255)
    company = models.ForeignKey(Company, on_delete=models.CASCADE)
    address = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'branches'
        managed = True


class Departament(models.Model):
    name = models.CharField(max_length=255)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    responsible_user = models.ForeignKey('user.User', on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'departments'
        managed = True


class Employees(models.Model):
    user = models.OneToOneField('user.User', on_delete=models.PROTECT, related_name='employee')

    status = models.CharField(max_length=55, choices=EmployerStatus.CHOICES, default=EmployerStatus.RESERVE)
    type = models.CharField(max_length=55, choices=EmployerType.CHOICES, default=EmployerType.SIMPLE)
    payment_type = models.CharField(max_length=55, choices=PymentType.CHOICES, default=PymentType.PIECE_WORK)

    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=255)
    img = models.ImageField(null=True, blank=True)
    hiring_date = models.DateTimeField()
    address = models.CharField(max_length=255)
    passport_number = models.CharField(max_length=255)
    passport_code = models.IntegerField(default=0)
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    department = models.ForeignKey('Departament', on_delete=models.PROTECT, null=True, blank=True)
    group = models.ForeignKey('Group', on_delete=models.PROTECT, null=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, null=True, blank=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'employees'
        managed = True


class ReserveEmpolyer(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.PROTECT, related_name='reserve_employees')
    start_date = models.DateField()
    end_date = models.DateField()
    starting_salary = models.DecimalField(max_digits=2, decimal_places=2)
    status = models.CharField(max_length=55, choices=ReserveStatus.CHOICES, default=ReserveStatus.TRAINING)
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.employee.name

    class Meta:
        db_table = 'reserve_employers'
        managed = True


class SimpleEmployee(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.CASCADE, related_name='simple_employees')
    position = models.CharField(max_length=100)  # Lavozimi
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)  # Soatbay stavka
    working_hours = models.DecimalField(max_digits=5, decimal_places=2)  # Kunlik ish soati
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.employee.name

    class Meta:
        db_table = 'simple_employee'
        managed = True


class AUPEmployee(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.PROTECT, related_name='aup_employees')
    position = models.CharField(max_length=100)  # Lavozimi
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2)  # Soatbay stavka
    working_hours = models.DecimalField(max_digits=5, decimal_places=2)  # Kunlik ish soati
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aup_employees'
        managed = True


class Salary(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.PROTECT)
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


class Group(models.Model):
    name = models.CharField(max_length=255)
    responsible_user = models.ForeignKey('user.User', on_delete=models.CASCADE)
    department = models.ForeignKey(Departament, on_delete=models.CASCADE)
    total_work_time = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'groups'
        managed = True


class TemperoryEmployer(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.PROTECT)
    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=255)

    class Meta:
        db_table = 'temporary_employees'
        managed = True


class TemperoryEmployeeSalary(models.Model):
    employee = models.OneToOneField('Employees', on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField()

    class Meta:
        db_table = 'temperory_employees'
        managed = True


class Attendance(models.Model):
    """
    Asosiy davomat modeli.
    Kengaytirilishi mumkin bo'lgan asosiy struktura.
    """
    ATTENDANCE_STATUS = [
        ('PRESENT', 'Keldi'),
        ('ABSENT', 'Kelmadi'),
        ('LATE', 'Kechikdi'),
        ('OVERTIME', "Qo'shimcha ishladi"),
    ]

    # Asosiy maydonlar
    employee = models.ForeignKey('Employees', on_delete=models.CASCADE, related_name='attendances')
    date = models.DateField(auto_now_add=True)
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=ATTENDANCE_STATUS, default='PRESENT')

    # Ish soatlari
    work_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # jami ish soati
    overtime_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # qushimcha ishlagan soati

    # Qo'shimcha maydonlar (kengaytirish uchun)
    comment = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendance'
        ordering = ['-date', '-check_in']

    def __str__(self):
        return f"{self.employee.name} - {self.date}"

    def save(self, *args, **kwargs):
        """
        Ish soatlarini hisoblash
        """
        if self.check_out and self.check_in:
            # Ish vaqtini hisoblash
            time_diff = self.check_out - self.check_in
            total_hours = time_diff.total_seconds() / 3600  # Soatlarga konvertatsiya

            # Standart ish kuni (8 soat)
            standard_hours = 8

            # Oddiy va qo'shimcha soatlarni hisoblash
            if total_hours <= standard_hours:
                self.work_hours = total_hours
                self.overtime_hours = 0
            else:
                self.work_hours = standard_hours
                self.overtime_hours = total_hours - standard_hours

        super().save(*args, **kwargs)

    @property
    def total_hours(self):
        """Jami ishlangan soatlar"""
        return float(self.work_hours) + float(self.overtime_hours)

    @classmethod
    def get_monthly_report(cls, employee, year, month):
        """
        Oylik hisobot olish
        """
        attendances = cls.objects.filter(
            employee=employee,
            date__year=year,
            date__month=month
        )

        total_days = attendances.count()
        present_days = attendances.filter(status='PRESENT').count()
        late_days = attendances.filter(status='LATE').count()
        overtime_days = attendances.filter(status='OVERTIME').count()

        total_work_hours = sum(float(a.work_hours) for a in attendances)
        total_overtime_hours = sum(float(a.overtime_hours) for a in attendances)

        return {
            'total_days': total_days,
            'present_days': present_days,
            'late_days': late_days,
            'overtime_days': overtime_days,
            'total_work_hours': total_work_hours,
            'total_overtime_hours': total_overtime_hours,
        }
