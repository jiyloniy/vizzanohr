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
