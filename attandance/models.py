from django.db import models
from django.core.validators import MinValueValidator

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def validate_not_empty(value):
    """
    Validate that the value is not an empty string.

    Args:
        value (str): The value to validate

    Raises:
        ValidationError: If the value is None, an empty string, or contains only whitespace
    """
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
    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=255)
    group = models.OneToOneField('Group', on_delete=models.CASCADE, null=True, blank=True)

    user = models.OneToOneField('user.User', on_delete=models.CASCADE, null=True, blank=True)

    payment_type = models.CharField(
        max_length=255,
        choices=[('monthly', 'monthly'), ('cash', 'cash')],
        validators=[validate_not_empty]  # You'd need to define this custom validator
    )

    salary = models.IntegerField(validators=[MinValueValidator(0)], null=True, blank=True)
    hiring_date = models.DateField(auto_created=True)
    status = models.CharField(max_length=255)
    img = models.ImageField(null=True,blank=True)
    address = models.CharField(max_length=255)
    passport_number = models.CharField(max_length=255)
    comment = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = 'employees'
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

class Attendances(models.Model):
    employee = models.ForeignKey(Employees, on_delete=models.CASCADE)
    date = models.DateField()
    check_in = models.TimeField()
    check_out = models.TimeField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'attendances'
        managed = True



class Models(models.Model):
    name = models.CharField(max_length=255)
    color = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'models'
        managed = True
#
#
# class Standarwork(models.Model):
