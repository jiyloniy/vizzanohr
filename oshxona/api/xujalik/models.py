from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from employer.models.models import Branch
from user.models import User


class UtilityType:
    """
    Static utility types with simple choices
    """
    ELECTRICITY = 'electricity'
    WATER = 'water'
    GAS = 'gas'

    CHOICES = [
        (ELECTRICITY, 'Elektr energiya'),
        (WATER, 'Suv'),
        (GAS, 'Gaz')
    ]

    @classmethod
    def get_description(cls, utility_type):
        """
        Return the description for a given utility type
        """
        descriptions = {
            cls.ELECTRICITY: 'Elektr energiya - ishlab chiqarish va ishchi joylarni elektr bilan ta\'minlash uchun zarur bo\'lgan resurs',
            cls.WATER: 'Ichimlik suvi - ishlab chiqarish jarayonida va ishchilarning ehtiyojlari uchun kerak bo\'ladigan resurs',
            cls.GAS: 'Gaz - ishlab chiqarish jarayonida texnologik jarayon va ishoxonalarni isitish uchun zarur bo\'lgan resurs'
        }
        return descriptions.get(utility_type, '')
class DailyUtilityConsumption(models.Model):
    """
    Kunlik utility iste'mol qilish hisoboti
    Bir kunda bir marta yoziladi
    """
    branch = models.ForeignKey(
        Branch,
        on_delete=models.PROTECT,
        related_name='utility_consumptions'
    )

    utility_type = models.CharField(
        max_length=50,
        choices=UtilityType.CHOICES
    )

    date = models.DateField()

    # Iste'mol miqdori
    consumption = models.DecimalField(
        max_digits=15,
        decimal_places=3,
        validators=[MinValueValidator(0)],
        help_text="Kunlik iste'mol miqdori"
    )

    # Ixtiyoriy izoh
    notes = models.TextField(blank=True, null=True)

    # Kuzatish
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='utility_consumptions'
    )

    def __str__(self):
        return f"{self.branch.name} - {self.get_utility_type_display()} - {self.date}"

    class Meta:
        db_table = 'daily_utility_consumptions'
        unique_together = ['branch', 'utility_type', 'date']
        ordering = ['-date']
        indexes = [
            models.Index(fields=['branch', 'date']),
            models.Index(fields=['utility_type', 'date']),
        ]
        verbose_name = 'Kunlik Utility Iste\'moli'
        verbose_name_plural = 'Kunlik Utility Iste\'mollari'
