from django.core.validators import MinValueValidator
from django.db import models

from employer.models.models import Branch, Employees


class Calendar(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='calendar')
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


class GasConsumption(models.Model):
    """Gaz sarfiyoti modeli"""
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='gas_consumptions')
    month = models.IntegerField()
    year = models.IntegerField()

    # Narx va summa
    price_per_unit = models.DecimalField("Narxi (so'm/m³)", max_digits=10, decimal_places=2)

    notes = models.TextField("Izohlar", blank=True)
    recorded_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Kiritdi")

    class Meta:
        verbose_name = "Gaz sarfiyoti"
        verbose_name_plural = "Gaz sarfiyotlari"
        db_table = 'gas_consumption'
        unique_together = ['branch', 'year', 'month']


class ElectricityConsumption(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='electr_consumptions')
    month = models.IntegerField()
    year = models.IntegerField()

    # Narx va summa
    price_per_unit = models.DecimalField("Narxi (so'm/m³)", max_digits=10, decimal_places=2)

    notes = models.TextField("Izohlar", blank=True)
    recorded_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Kiritdi")

    class Meta:
        db_table = 'electricity_consumption'
        verbose_name = "Elektr sarfiyoti"
        verbose_name_plural = "Elektr sarfiyotlari"
        unique_together = ['branch', 'year', 'month']


class WaterConsumption(models.Model):
    """Suv sarfiyoti modeli"""
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='water_consumptions')
    month = models.IntegerField()
    year = models.IntegerField()

    # Narx va summa
    price_per_unit = models.DecimalField("Narxi (so'm/m³)", max_digits=10, decimal_places=2)

    notes = models.TextField("Izohlar", blank=True)
    recorded_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Kiritdi")

    class Meta:
        db_table = 'water_consumption'
        verbose_name = "Suv sarfiyoti"
        verbose_name_plural = "Suv sarfiyotlari"
        unique_together = ['branch', 'year', 'month']


class ProfitTax(models.Model):
    """Foyda solig'i modeli"""
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='profit_taxes')

    # Asosiy ma'lumotlar
    tax_rate = models.DecimalField("Soliq stavkasi (%)", max_digits=5, decimal_places=2,
                                   validators=[MinValueValidator(0)])

    notes = models.TextField("Izohlar", blank=True)
    recorded_by = models.ForeignKey(Employees, on_delete=models.PROTECT, verbose_name="Kiritdi")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    month = models.IntegerField()
    year = models.IntegerField()

    class Meta:
        db_table = 'profit_tax'
        verbose_name = "Foyda solig'i"
        verbose_name_plural = "Foyda soliqlari"
        unique_together = ['branch', 'month', 'year']
