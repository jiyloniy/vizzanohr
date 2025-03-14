from django.db import models

from employer.models.mdoels2 import Item, Markets
from employer.models.models import Branch, Employees
from oshxona.models import Product


class KitchenMarket(models.Model):
    """Kitchen specific markets/suppliers"""
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    contact = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "kitchen_markets"
        verbose_name = "Kitchen Market"
        verbose_name_plural = "Kitchen Markets"



class DebtKitchen(models.Model):
    """Oshxona uchun qarzlar"""

    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    created_by = models.ForeignKey(Employees, on_delete=models.CASCADE)
    debt_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    debt_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    usd_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    debt_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        name = self.name
        if not name:
            id = self.id
            self.name = f"Debt #{id}"

        return super().save(*args, **kwargs)

    class Meta:
        db_table = "debt_kitchens"


class DebtKitchenItem(models.Model):
    """Oshxona uchun qarzlar"""
    debt_kitchen = models.ForeignKey(DebtKitchen, on_delete=models.CASCADE,related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    market = models.ForeignKey(KitchenMarket, on_delete=models.CASCADE)
    debt_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    debt_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.debt_kitchen.name} - {self.product.name} - {self.market.name}"

    class Meta:
        db_table = "debt_kitchen_items"


class WareHouseDebt(models.Model):
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(Employees, on_delete=models.CASCADE)
    debt_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    debt_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    usd_rate = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    debt_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)    
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        name = self.name
        if not name:
            id = self.id
            self.name = f"Debt #{id}"

        return super().save(*args, **kwargs)

    class Meta:
        db_table = "ware_house_debts"


class Shop(models.Model):
    name = models.CharField(max_length=200)
    class Meta:
        db_table = "shop"

class WareHouseDebtItem(models.Model):
    debt_warehouse = models.ForeignKey(WareHouseDebt, on_delete=models.CASCADE,related_name='items')
    product = models.ForeignKey(Item, on_delete=models.PROTECT)
    market = models.ForeignKey(Shop, on_delete=models.PROTECT)
    debt_usd = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    debt_uzs = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.debt_warehouse.name} - {self.product.name} - {self.market.name}"

    class Meta:
        db_table = "ware_house_debt_items"
