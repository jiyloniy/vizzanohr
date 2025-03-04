from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from employer.models.models import Employees, Branch


class Product(models.Model):
    UNIT_CHOICES = [
        ('KG', 'Kilogramm'),
        ('GR', 'Gramm'),
        ('LT', 'Litr'),
        ('ML', 'Millilitr'),
        ('PC', 'Dona'),
        ('BX', 'Quti'),
        ('PK', 'Paket'),
        ('BN', 'Bog\'lam'),
        ('CT', 'Karton'),
    ]
    """Oshxona uchun mahsulotlar"""
    name = models.CharField(max_length=100)
    img = models.ImageField(upload_to='product_images', blank=True, null=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=20, choices=UNIT_CHOICES, default='KG')
    min_quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "kitchen_products"


class Stock(models.Model):
    """Ombordagi mahsulotlar qoldig'i"""
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    last_updated = models.DateTimeField(auto_now=True)

    def is_low_stock(self):
        """Mahsulot miqdori minimal miqdordan kam qolganligi tekshirish"""
        return self.quantity < self.product.min_quantity

    def __str__(self):
        return f"{self.product.name}: {self.quantity} ({self.branch.name})"

    class Meta:
        db_table = "kitchen_stock"
        unique_together = ['branch', 'product']


class PriceTracking(models.Model):
    """Mahsulotlar narxi tarixi"""
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    branch = models.ForeignKey(Branch, on_delete=models.CASCADE)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(Employees, on_delete=models.PROTECT)

    def __str__(self):
        return f"{self.product.name} - {self.price} - {self.date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = "kitchen_price_tracking"


class Income(models.Model):
    """Mahsulotlar kirimi"""
    STATUS_CHOICES = [
        ('DRAFT', 'Qoralama'),
        ('COMPLETED', 'Yakunlangan'),
        ('CANCELLED', 'Bekor qilingan'),
    ]
    number = models.CharField(max_length=50)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    date = models.DateTimeField()
    supplier = models.ForeignKey(Employees, on_delete=models.PROTECT)
    invoice_number = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Fix for the Income model's save method
    def save(self, *args, **kwargs):
        # First save to get the ID
        is_new = self.pk is None
        super().save(*args, **kwargs)

        # Then update the number if it's a new object
        if is_new or not self.number:
            self.number = f"IN-{self.pk}"
            # Use update_fields to avoid triggering full save again
            super().save(update_fields=['number'])

    def complete(self):
        """Kirimni yakunlash va stokni yangilash"""
        if self.status == 'COMPLETED':
            raise ValueError("Bu kirim allaqachon yakunlangan")

        # Stokni yangilash
        for item in self.incomeitems.all():
            stock, created = Stock.objects.get_or_create(
                branch=self.branch,
                product=item.product,
                defaults={'quantity': 0}
            )

            # Stok miqdorini yangilash
            stock.quantity += item.quantity
            stock.save()

            # Narx tarixini saqlash
            PriceTracking.objects.create(
                branch=self.branch,
                product=item.product,
                price=item.price,
                recorded_by=self.supplier
            )

        # Kirim holatini yangilash
        self.status = 'COMPLETED'
        self.save()

    def get_total_amount(self):
        return sum(item.quantity * item.price for item in self.incomeitems.all())

    def __str__(self):
        return f"Kirim #{self.id} - {self.date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = "kitchen_income"


class IncomeItem(models.Model):
    """Kirim elementlari"""
    income = models.ForeignKey(Income, related_name='incomeitems', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    price = models.DecimalField(max_digits=12, decimal_places=2)

    def get_total_price(self):
        return self.quantity * self.price

    def __str__(self):
        return f"{self.product.name} - {self.quantity}"

    class Meta:
        db_table = "kitchen_income_items"


class BranchTransfer(models.Model):
    """Filiallar o'rtasida o'tkazma"""
    STATUS_CHOICES = [
        ('DRAFT', 'Qoralama'),
        ('COMPLETED', 'Yakunlangan'),
        ('CANCELLED', 'Bekor qilingan'),
    ]
    number = models.CharField(max_length=50,blank=True)
    from_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='outgoing_transfers')
    to_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='incoming_transfers')
    date = models.DateTimeField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT)
    to_employee = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='received_transfers')
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        # First save to get the ID
        is_new = self.pk is None
        super().save(*args, **kwargs)

        # Then update the number if it's a new object
        if is_new or not self.number:
            self.number = f"IN-{self.pk}"
            # Use update_fields to avoid triggering full save again
            super().save(update_fields=['number'])

    def complete(self):
        """Transfer bajarish"""
        if self.status == 'COMPLETED':
            raise ValueError("Bu o'tkazma allaqachon yakunlangan")

        # Yetarli mahsulot borligini tekshirish
        for item in self.transferitems.all():
            stock = Stock.objects.filter(
                branch=self.from_branch,
                product=item.product
            ).first()

            if not stock or stock.quantity < item.quantity:
                raise ValueError(f"{item.product.name} uchun yetarli miqdor yo'q")

        # Jo'natilgan filialdan chiqarish
        for item in self.transferitems.all():
            from_stock = Stock.objects.get(
                branch=self.from_branch,
                product=item.product
            )

            from_stock.quantity -= item.quantity
            from_stock.save()



        # O'tkazma holatini yangilash
        self.status = 'COMPLETED'
        self.save()

    def __str__(self):
        return f"O'tkazma #{self.id} - {self.from_branch.name} → {self.to_branch.name}"

    class Meta:
        db_table = "kitchen_branch_transfers"


class TransferItem(models.Model):
    """O'tkazma elementlari"""
    transfer = models.ForeignKey(BranchTransfer, related_name='transferitems', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.product.name} - {self.quantity}"

    class Meta:
        db_table = "kitchen_transfer_items"


class Recipe(models.Model):
    """Taomlar retsepti"""
    name = models.CharField(max_length=100)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_cost_per_serving(self):
        """
        Retseptning bir porsiya uchun tannarxini hisoblash
        """
        total_cost = 0
        branch = self.branch

        # Har bir ingredient uchun
        for ingredient in self.recipeingredients.all():
            # Ingredientning oxirgi narxini olish
            latest_price = PriceTracking.objects.filter(
                product=ingredient.product,
                branch=branch
            ).order_by('-date').first()

            # Agar narx topilsa, uni miqdorga ko'paytirib jami qiymatga qo'shish
            if latest_price:
                ingredient_cost = latest_price.price * ingredient.quantity
                total_cost += ingredient_cost

        return total_cost

    def __str__(self):
        return self.name

    class Meta:
        db_table = "kitchen_recipes"


class RecipeIngredient(models.Model):
    """Retsept tarkibidagi ingredientlar"""
    recipe = models.ForeignKey(Recipe, related_name='recipeingredients', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return f"{self.recipe.name} - {self.product.name} ({self.quantity})"

    class Meta:
        db_table = "kitchen_recipe_ingredients"
        unique_together = ['recipe', 'product']


class CookedMeal(models.Model):
    STATUS_CHOICES = [
        ('breakfast', 'Nonushta'),
        ('lanch', 'Tushlik'),
        ('dinner', 'Kechki ovqat'),
    ]
    """Pishirilgan taom hisoboti"""
    date = models.DateField()
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    meal_type = models.CharField(choices=STATUS_CHOICES, max_length=10, default='breakfast')
    recipe = models.ForeignKey(Recipe, on_delete=models.PROTECT)
    servings = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cooked_by = models.ForeignKey(Employees, on_delete=models.PROTECT, related_name='cooked_meals')
    cooked_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)
    is_cooked = models.BooleanField(default=False)

    class Meta:
        db_table = "kitchen_cooked_meals"
        # unique_together = ['date', 'branch', 'meal_type']


class Outcome(models.Model):
    """Mahsulotlar chiqimi"""
    STATUS_CHOICES = [
        ('DRAFT', 'Qoralama'),
        ('COMPLETED', 'Yakunlangan'),
        ('CANCELLED', 'Bekor qilingan'),
    ]

    branch = models.ForeignKey(Branch, on_delete=models.PROTECT)
    date = models.DateTimeField(default=timezone.now)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='DRAFT')
    created_by = models.ForeignKey(Employees, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    def complete(self):
        """Chiqimni yakunlash va stokni yangilash"""
        if self.status == 'COMPLETED':
            raise ValueError("Bu chiqim allaqachon yakunlangan")

        # Stokni yangilash
        for item in self.items.all():
            try:
                stock = Stock.objects.get(branch=self.branch, product=item.product)

                if stock.quantity < item.quantity:
                    raise ValueError(
                        f"{item.product.name} uchun yetarli miqdor yo'q: mavjud {stock.quantity}, kerak {item.quantity}")

                stock.quantity -= item.quantity
                stock.save()

            except Stock.DoesNotExist:
                raise ValueError(f"{item.product.name} omborxonada mavjud emas")

        # Chiqim holatini yangilash
        self.status = 'COMPLETED'
        self.save()

    def cancel(self):
        """Chiqimni bekor qilish"""
        if self.status == 'CANCELLED':
            raise ValueError("Bu chiqim allaqachon bekor qilingan")

        if self.status == 'COMPLETED':
            # Stokni qaytarish
            for item in self.outcomeitems.all():
                stock, created = Stock.objects.get_or_create(
                    branch=self.branch,
                    product=item.product,
                    defaults={'quantity': 0}
                )

                # Stok miqdorini qaytarish
                stock.quantity += item.quantity
                stock.save()

        # Chiqim holatini yangilash
        self.status = 'CANCELLED'
        self.save()

    def __str__(self):
        return f"Chiqim #{self.id} - {self.date.strftime('%d.%m.%Y')}"

    class Meta:
        db_table = "kitchen_outcome"


class OutcomeItem(models.Model):
    """Chiqim elementlari"""
    outcome = models.ForeignKey(Outcome, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    notes = models.TextField(null=True, blank=True)

    def get_last_price(self):
        """
        Mahsulotning oxirgi narxini qaytaradi.
        Quyidagi tartibda narxni izlaydi:
        1. Chiqim sanasidagi yoki undan oldingi eng oxirgi narx
        2. Agar topilmasa, umuman oxirgi narx
        3. Agar narx umuman topilmasa, 0 qaytaradi
        """
        # Chiqim sanasidagi yoki undan oldingi narxni izlash
        last_price = PriceTracking.objects.filter(
            product=self.product,
            branch=self.outcome.branch,
            date__lte=self.outcome.date
        ).order_by('-date').first()

        # Agar topilmasa, umuman oxirgi narxni olish
        if not last_price:
            last_price = PriceTracking.objects.filter(
                product=self.product,
                branch=self.outcome.branch
            ).order_by('-date').first()

        return last_price.price if last_price else 0

    class Meta:
        db_table = 'kitchen_outcome_items'
