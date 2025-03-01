# from django.db import models
# from django.core.validators import MinValueValidator
# from django.utils import timezone
# from django.db.models import Sum
# from decimal import Decimal
#
#
# class Unit(models.Model):
#     """O'lchov birliklari"""
#     UNIT_CHOICES = [
#         ('KG', 'Kilogramm'),
#         ('GR', 'Gramm'),
#         ('LT', 'Litr'),
#         ('ML', 'Millilitr'),
#         ('PC', 'Dona'),
#         ('BX', 'Quti'),
#         ('PK', 'Paket'),
#         ('BN', 'Bog\'lam'),
#         ('CT', 'Karton'),
#     ]
#
#     name = models.CharField(max_length=50, choices=UNIT_CHOICES)
#
#     def __str__(self):
#         return self.get_name_display()
#
#     class Meta:
#         db_table = "kitchen_units"
#
#
# class Product(models.Model):
#     UNIT_CHOICES = [
#         ('KG', 'Kilogramm'),
#         ('GR', 'Gramm'),
#         ('LT', 'Litr'),
#         ('ML', 'Millilitr'),
#         ('PC', 'Dona'),
#         ('BX', 'Quti'),
#         ('PK', 'Paket'),
#         ('BN', 'Bog\'lam'),
#         ('CT', 'Karton'),
#     ]
#     """Oshxona uchun mahsulotlar"""
#     name = models.CharField(max_length=100)
#     description = models.TextField(blank=True)
#
#     unit = models.CharField(max_length=20, choices=UNIT_CHOICES, default='KG')
#     min_quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
#     barcode = models.CharField(max_length=50, blank=True, null=True)
#     average_daily_consumption = models.DecimalField(max_digits=10, decimal_places=2, default=0)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def __str__(self):
#         return self.name
#
#     class Meta:
#         db_table = "kitchen_products"
#
#
# class Stock(models.Model):
#     """Ombordagi mahsulotlar qoldig'i"""
#     branch = models.ForeignKey('models.Branch', on_delete=models.CASCADE)
#     product = models.ForeignKey(Product, on_delete=models.CASCADE)
#     quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
#     last_updated = models.DateTimeField(auto_now=True)
#
#     def is_low_stock(self):
#         """Mahsulot miqdori minimal miqdordan kam qolganligi tekshirish"""
#         return self.quantity < self.product.min_quantity
#
#     def days_remaining(self):
#         """O'rtacha sarfiyot asosida qancha kunga yetishi"""
#         if self.product.average_daily_consumption <= 0:
#             return float('inf')  # Cheksiz (sarfiyot yo'q)
#
#         return self.quantity / self.product.average_daily_consumption
#
#     def __str__(self):
#         return f"{self.product.name}: {self.quantity} ({self.branch.name})"
#
#     class Meta:
#         db_table = "kitchen_stock"
#         unique_together = ['branch', 'product']
#
#
# class PriceTracking(models.Model):
#     """Mahsulotlar narxi tarixi"""
#     product = models.ForeignKey(Product, on_delete=models.CASCADE)
#     price = models.DecimalField(max_digits=12, decimal_places=2)
#     date = models.DateTimeField(auto_now_add=True)
#     recorded_by = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#
#     def __str__(self):
#         return f"{self.product.name} - {self.price} - {self.date.strftime('%d.%m.%Y')}"
#
#     class Meta:
#         db_table = "kitchen_price_tracking"
#
#
# class Income(models.Model):
#     """Mahsulotlar kirimi"""
#     STATUS_CHOICES = [
#         ('DRAFT', 'Qoralama'),
#         ('COMPLETED', 'Yakunlangan'),
#         ('CANCELLED', 'Bekor qilingan'),
#     ]
#
#     branch = models.ForeignKey('models.Branch', on_delete=models.PROTECT)
#     date = models.DateTimeField(default=timezone.now)
#     supplier = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#     invoice_number = models.CharField(max_length=50, blank=True)
#     status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
#     notes = models.TextField(blank=True)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def complete(self):
#         """Kirimni yakunlash va stokni yangilash"""
#         if self.status == 'COMPLETED':
#             raise ValueError("Bu kirim allaqachon yakunlangan")
#
#         # Stokni yangilash
#         for item in self.incomeitems.all():
#             stock, created = Stock.objects.get_or_create(
#                 branch=self.branch,
#                 product=item.product,
#                 defaults={'quantity': 0}
#             )
#
#             # Stok miqdorini yangilash
#             stock.quantity += item.quantity
#             stock.save()
#
#             # Narx tarixini saqlash
#             PriceTracking.objects.create(
#                 product=item.product,
#                 price=item.price,
#                 recorded_by=self.supplier
#             )
#
#         # Kirim holatini yangilash
#         self.status = 'COMPLETED'
#         self.save()
#
#     def get_total_amount(self):
#         return sum(item.quantity * item.price for item in self.incomeitems.all())
#
#     def __str__(self):
#         return f"Kirim #{self.id} - {self.date.strftime('%d.%m.%Y')}"
#
#     class Meta:
#         db_table = "kitchen_income"
#
#
# class IncomeItem(models.Model):
#     """Kirim elementlari"""
#     income = models.ForeignKey(Income, related_name='incomeitems', on_delete=models.CASCADE)
#     product = models.ForeignKey(Product, on_delete=models.PROTECT)
#     quantity = models.DecimalField(max_digits=10, decimal_places=2)
#     price = models.DecimalField(max_digits=12, decimal_places=2)
#
#     def get_total_price(self):
#         return self.quantity * self.price
#
#     def __str__(self):
#         return f"{self.product.name} - {self.quantity}"
#
#     class Meta:
#         db_table = "kitchen_income_items"
#
#
# class BranchTransfer(models.Model):
#     """Filiallar o'rtasida o'tkazma"""
#     STATUS_CHOICES = [
#         ('DRAFT', 'Qoralama'),
#         ('COMPLETED', 'Yakunlangan'),
#         ('CANCELLED', 'Bekor qilingan'),
#     ]
#
#     from_branch = models.ForeignKey('models.Branch', on_delete=models.PROTECT, related_name='outgoing_transfers')
#     to_branch = models.ForeignKey('models.Branch', on_delete=models.PROTECT, related_name='incoming_transfers')
#     date = models.DateTimeField(default=timezone.now)
#     status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
#     created_by = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#     to_employee = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#     notes = models.TextField(blank=True)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def complete(self):
#         """Transfer bajarish"""
#         if self.status == 'COMPLETED':
#             raise ValueError("Bu o'tkazma allaqachon yakunlangan")
#
#         # Yetarli mahsulot borligini tekshirish
#         for item in self.transferitems.all():
#             stock = Stock.objects.filter(
#                 branch=self.from_branch,
#                 product=item.product
#             ).first()
#
#             if not stock or stock.quantity < item.quantity:
#                 raise ValueError(f"{item.product.name} uchun yetarli miqdor yo'q")
#
#         # Jo'natilgan filialdan chiqarish
#         for item in self.transferitems.all():
#             from_stock = Stock.objects.get(
#                 branch=self.from_branch,
#                 product=item.product
#             )
#
#             from_stock.quantity -= item.quantity
#             from_stock.save()
#
#             # Qabul qiluvchi filialga qo'shish
#             to_stock, created = Stock.objects.get_or_create(
#                 branch=self.to_branch,
#                 product=item.product,
#                 defaults={'quantity': 0}
#             )
#
#             to_stock.quantity += item.quantity
#             to_stock.save()
#
#         # O'tkazma holatini yangilash
#         self.status = 'COMPLETED'
#         self.save()
#
#     def __str__(self):
#         return f"O'tkazma #{self.id} - {self.from_branch.name} → {self.to_branch.name}"
#
#     class Meta:
#         db_table = "kitchen_branch_transfers"
#
#
# class TransferItem(models.Model):
#     """O'tkazma elementlari"""
#     transfer = models.ForeignKey(BranchTransfer, related_name='transferitems', on_delete=models.CASCADE)
#     product = models.ForeignKey(Product, on_delete=models.PROTECT)
#     quantity = models.DecimalField(max_digits=10, decimal_places=2)
#
#     def __str__(self):
#         return f"{self.product.name} - {self.quantity}"
#
#     class Meta:
#         db_table = "kitchen_transfer_items"
#
#
# class Recipe(models.Model):
#     """Taomlar retsepti"""
#     name = models.CharField(max_length=100)
#     description = models.TextField(blank=True)
#     servings = models.PositiveIntegerField(default=1, help_text="Odatiy porsiya soni")
#     created_by = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#
#     def get_cost_per_serving(self):
#         """Bir porsiya taomning tannarxini hisoblash"""
#         total_cost = Decimal('0.0')
#
#         for item in self.recipeingredients.all():
#             # So'nggi narxni olish
#             latest_price = PriceTracking.objects.filter(
#                 product=item.product
#             ).order_by('-date').first()
#
#             if latest_price:
#                 total_cost += item.quantity * latest_price.price
#
#         return total_cost / self.servings if self.servings > 0 else 0
#
#     def __str__(self):
#         return self.name
#
#     class Meta:
#         db_table = "kitchen_recipes"
#
#
# class RecipeIngredient(models.Model):
#     """Retsept tarkibidagi ingredientlar"""
#     recipe = models.ForeignKey(Recipe, related_name='recipeingredients', on_delete=models.CASCADE)
#     product = models.ForeignKey(Product, on_delete=models.PROTECT)
#     quantity = models.DecimalField(max_digits=10, decimal_places=2)
#
#     def __str__(self):
#         return f"{self.recipe.name} - {self.product.name} ({self.quantity})"
#
#     class Meta:
#         db_table = "kitchen_recipe_ingredients"
#         unique_together = ['recipe', 'product']
#
#
# class MealType(models.Model):
#     """Ovqatlanish vaqti turlari (nonushta, tushlik, kechki ovqat)"""
#     name = models.CharField(max_length=50)
#
#     def __str__(self):
#         return self.name
#
#     class Meta:
#         db_table = "kitchen_meal_types"
#
#
# class CookedMeal(models.Model):
#     STATUS_CHOICES = [
#         ('breakfast', 'nonushta'),
#         ('lanch', 'Tushlik'),
#         ('dinner', 'Kechki ovqat'),
#     ]
#     """Pishirilgan taom hisoboti"""
#     date = models.DateField(default=timezone.now)
#     branch = models.ForeignKey('models.Branch', on_delete=models.PROTECT)
#     meal_type = models.CharField(choices=STATUS_CHOICES, max_length=10, default='DRAFT')
#     recipe = models.ForeignKey(Recipe, on_delete=models.PROTECT)
#     servings = models.PositiveIntegerField(validators=[MinValueValidator(1)])
#     total_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
#     cooked_by = models.ForeignKey('models.Employees', on_delete=models.PROTECT, related_name='cooked_meals')
#     cooked_at = models.DateTimeField(auto_now_add=True)
#     notes = models.TextField(blank=True)
#
#     def cook(self):
#         """Taomni pishirish va mahsulotlarni ombordan chiqarish"""
#         ingredients = self.recipe.recipeingredients.all()
#         total_cost = Decimal('0.0')
#
#         # Har bir ingredient uchun mahsulotlar qoldig'ini tekshirish
#         for ingredient in ingredients:
#             try:
#                 stock = Stock.objects.get(product=ingredient.product, branch=self.branch)
#                 required_quantity = ingredient.quantity * self.servings / self.recipe.servings
#
#                 if stock.quantity < required_quantity:
#                     raise ValueError(
#                         f"{ingredient.product.name} yetarli emas. Kerak: {required_quantity}, Mavjud: {stock.quantity}")
#
#                 # Eng oxirgi narxni olish
#                 latest_price = PriceTracking.objects.filter(
#                     product=ingredient.product
#                 ).order_by('-date').first()
#
#                 if latest_price:
#                     ingredient_cost = required_quantity * latest_price.price
#                     total_cost += ingredient_cost
#
#             except Stock.DoesNotExist:
#                 raise ValueError(f"{ingredient.product.name} omborxonada mavjud emas")
#
#         # Mahsulotlarni ombordan chiqarish
#         outcome = Outcome.objects.create(
#             branch=self.branch,
#             date=timezone.now(),
#             description=f"{self.date} - {self.meal_type.name} - {self.recipe.name}",
#             created_by=self.cooked_by,
#             status='COMPLETED'
#         )
#
#         for ingredient in ingredients:
#             required_quantity = ingredient.quantity * self.servings / self.recipe.servings
#             stock = Stock.objects.get(product=ingredient.product, branch=self.branch)
#
#             OutcomeItem.objects.create(
#                 outcome=outcome,
#                 product=ingredient.product,
#                 quantity=required_quantity
#             )
#
#             stock.quantity -= required_quantity
#             stock.save()
#
#         # Jami pul miqdorini saqlash
#         self.total_cost = total_cost
#         self.save()
#
#         return outcome
#
#     def __str__(self):
#         return f"{self.date.strftime('%d.%m.%Y')} - {self.meal_type.name} - {self.recipe.name} ({self.servings} porsiya)"
#
#     class Meta:
#         db_table = "kitchen_cooked_meals"
#
#
# class Outcome(models.Model):
#     """Mahsulotlar chiqimi"""
#     STATUS_CHOICES = [
#         ('DRAFT', 'Qoralama'),
#         ('COMPLETED', 'Yakunlangan'),
#         ('CANCELLED', 'Bekor qilingan'),
#     ]
#
#     branch = models.ForeignKey('models.Branch', on_delete=models.PROTECT)
#     date = models.DateTimeField(default=timezone.now)
#     description = models.TextField()
#     status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
#     created_by = models.ForeignKey('models.Employees', on_delete=models.PROTECT)
#     created_at = models.DateTimeField(auto_now_add=True)
#
#     def complete(self):
#         """Chiqimni yakunlash va stokni yangilash"""
#         if self.status == 'COMPLETED':
#             raise ValueError("Bu chiqim allaqachon yakunlangan")
#
#         # Stokni yangilash
#         for item in self.outcomeitems.all():
#             try:
#                 stock = Stock.objects.get(branch=self.branch, product=item.product)
#
#                 if stock.quantity < item.quantity:
#                     raise ValueError(
#                         f"{item.product.name} uchun yetarli miqdor yo'q: mavjud {stock.quantity}, kerak {item.quantity}")
#
#                 stock.quantity -= item.quantity
#                 stock.save()
#
#             except Stock.DoesNotExist:
#                 raise ValueError(f"{item.product.name} omborxonada mavjud emas")
#
#         # Chiqim holatini yangilash
#         self.status = 'COMPLETED'
#         self.save()
#
#     def __str__(self):
#         return f"Chiqim #{self.id} - {self.date.strftime('%d.%m.%Y')}"
#
#     class Meta:
#         db_table = "kitchen_outcome"
#
#
# class OutcomeItem(models.Model):
#     """Chiqim elementlari"""
#     outcome = models.ForeignKey(Outcome, related_name='outcomeitems', on_delete=models.CASCADE)
#     product = models.ForeignKey(Product, on_delete=models.PROTECT)
#     quantity = models.DecimalField(max_digits=10, decimal_places=2)
#
#     def __str__(self):
#         return f"{self.product.name} - {self.quantity}"
#
#     class Meta:
#         db_table = "kitchen_outcome_items"