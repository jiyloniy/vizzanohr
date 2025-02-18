from django.db import models

from employer.models.models import Employees, Branch


class Transport(models.Model):
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=100)
    address = models.CharField(max_length=100)
    code =models.CharField(max_length=100)
    # model  = models.CharField(max_length=100)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    salary = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)
    def __str__(self):
        return self.name

    class Meta:
        db_table = 'transport'
        managed = True


class TransportAttendance(models.Model):
    transport = models.ForeignKey(Transport, on_delete=models.PROTECT)
    checked_by = models.ForeignKey(Employees, on_delete=models.PROTECT)
    is_checked = models.BooleanField(default=False)
    date = models.DateTimeField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.transport.name

    class Meta:
        db_table = 'transport_attendance'

class TransportSalary(models.Model):
    transport = models.ForeignKey(Transport, on_delete=models.PROTECT)
    salary = models.FloatField()
    is_paid = models.BooleanField(default=False)
    date = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.transport.name

    class Meta:
        db_table = 'transport_salary'
        managed = True
#
#
# endi salaryga alohida bitta view chiqarib uniham filterlar bulsin  uni ham tuliq filterlar kerak buladi keyin bitta transport buyicha ham bitta tranport idsini junatilganda uni to'liq malumoti qachon kelgan kelmagan qancha pul