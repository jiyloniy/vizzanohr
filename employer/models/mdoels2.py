from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.core.validators import MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from employer.models.models import Branch, Group
from user.models import User


def validate_not_empty(value):
    if not value or (isinstance(value, str) and value.strip() == ""):
        raise ValidationError(_("This field cannot be empty."), code="invalid")


class Modell(models.Model):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "models"
        managed = True
        verbose_name = "Model"
        verbose_name_plural = "Models"


class SubModel(models.Model):
    name = models.CharField(max_length=255)
    model = models.ForeignKey(
        Modell, on_delete=models.PROTECT, related_name="submodels"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "sub_models"


class Contragent(models.Model):
    name = models.CharField(max_length=255)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "contragent"


class Orders(models.Model):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    quantity = models.IntegerField()
    status = models.CharField(max_length=255)
    start_date = models.DateTimeField()
    end_date = models.DateTimeField()
    rasxod = models.FloatField()
    contragent = models.ForeignKey(Contragent, on_delete=models.PROTECT)
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True
    )
    price = models.FloatField(blank=True, null=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "orders"
        managed = True
        verbose_name = "Order"
        verbose_name_plural = "Orders"


class OrderModels(models.Model):
    order = models.ForeignKey(
        Orders, on_delete=models.PROTECT, related_name="order_models"
    )
    material = models.ForeignKey("Item", on_delete=models.PROTECT)
    model = models.ForeignKey(Modell, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    rasxod = models.FloatField(blank=True, null=True)
    status = models.BooleanField(default=False)

    def __str__(self):
        return self.order.name

    class Meta:
        db_table = "order_models"
        managed = True
        verbose_name = "Order Model"
        verbose_name_plural = "Order Models"


class Sizes(models.Model):
    model = models.ForeignKey(Modell, on_delete=models.PROTECT)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "sizes"
        managed = True
        verbose_name = "Sizer"
        verbose_name_plural = "Sizers"


class Color(models.Model):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "colors"
        managed = True
        verbose_name = "Color"
        verbose_name_plural = "Colors"


class Unit(models.Model):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "units"
        managed = True
        verbose_name = "Unit"
        verbose_name_plural = "Units"


class ItemType(models.Model):
    name = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "item_types"


class Markets(models.Model):
    name = models.CharField(max_length=255)
    description = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    contact = models.CharField(max_length=255)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "markets"


class Item(models.Model):
    name = models.CharField(max_length=255)
    price = models.FloatField(
        validators=[
            MaxValueValidator(99999999999999999999),
        ]
    )
    unit = models.ForeignKey("Unit", on_delete=models.PROTECT)
    code = models.CharField(max_length=255, unique=True)
    color = models.ForeignKey("Color", on_delete=models.PROTECT)
    type = models.ForeignKey(ItemType, on_delete=models.PROTECT)
    image = models.ImageField(upload_to="rasmlar/", null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    qr_code = models.CharField(max_length=255, default=uuid4())

    def __str__(self):
        return self.name

    class Meta:
        db_table = "items"
        managed = True
        verbose_name = "Item"
        verbose_name_plural = "Items"


class ModelColor(models.Model):
    submodel = models.ForeignKey(SubModel, on_delete=models.PROTECT)
    color = models.ForeignKey(Color, on_delete=models.PROTECT)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "model_colors"


class Recip(models.Model):
    size = models.ForeignKey(Sizes, on_delete=models.PROTECT)
    item = models.ForeignKey("Item", on_delete=models.PROTECT)
    model_color = models.ForeignKey(
        ModelColor, on_delete=models.PROTECT, related_name="recipes"
    )
    quantity = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.size.name

    class Meta:
        db_table = "recipes"
        managed = True
        verbose_name = "Recip"
        verbose_name_plural = "Recips"


class OrderSubModels(models.Model):
    order_model = models.ForeignKey(
        OrderModels, on_delete=models.PROTECT, related_name="order_submmodel_order"
    )
    submodel = models.ForeignKey(
        SubModel, on_delete=models.PROTECT, related_name="order_sub_models"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.order_model.order.name

    class Meta:
        db_table = "order_sub_models"
        managed = True
        verbose_name = "Order Sub Model"
        verbose_name_plural = "Order Sub Models"


class OrderSubmodelSpend(models.Model):
    submodel = models.ForeignKey(
        OrderSubModels, on_delete=models.PROTECT, related_name="spends"
    )
    seconds = models.FloatField(null=True, blank=True)
    summa = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.submodel.order_model.order.name if self.submodel.order_model.order else "hechnoma"

    class Meta:
        db_table = "submodel_spends"


class OrderRecip(models.Model):
    order = models.ForeignKey(
        Orders, on_delete=models.PROTECT, related_name="order_recipi"
    )
    item = models.ForeignKey("Item", on_delete=models.PROTECT)
    quantity = models.IntegerField()
    submodel = models.ForeignKey("SubModel", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_recipes"


class OrderSizes(models.Model):
    order_model = models.ForeignKey(
        OrderModels, on_delete=models.PROTECT, related_name="order_models_sizes"
    )
    size = models.ForeignKey(Sizes, on_delete=models.PROTECT)
    quantity = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_sizes"


class Razryad(models.Model):
    name = models.CharField(max_length=255)
    salary = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        db_table = "razryads"


class TarificationCategories(models.Model):
    # tarification_categories
    name = models.CharField(max_length=255)
    submodel = models.ForeignKey("OrderSubModels", on_delete=models.PROTECT, related_name="tari_categories")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tarification_categories"


class TypeWriter(models.Model):
    name = models.CharField(max_length=255)
    comment = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "type_writers"
        managed = True
        verbose_name = "Type Writer"
        verbose_name_plural = "Type Writers"


class Tarifications(models.Model):
    tarification_category = models.ForeignKey("TarificationCategories", on_delete=models.PROTECT,
                                              related_name="tari_categori")
    user = models.ForeignKey("Employees", on_delete=models.PROTECT, related_name="tari_employer")
    name = models.CharField(max_length=255)
    razryad = models.ForeignKey(Razryad, on_delete=models.PROTECT, related_name="tari_razryad")
    typewriter = models.ForeignKey("TypeWriter", on_delete=models.PROTECT, related_name="tari_writer")
    second = models.FloatField()
    summa = models.FloatField()
    code = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "tarifications"
        managed = True
        verbose_name = "Tarifications"
        verbose_name_plural = "Tarifications"


class DailyWork(models.Model):
    """Kunlik bajarilgan ishlar"""
    employee = models.ForeignKey('Employees', on_delete=models.PROTECT)

    # Tarifikatsiya orqali barcha ma'lumotlarni olamiz
    tarification = models.ForeignKey('Tarifications', on_delete=models.PROTECT)
    is_own_task = models.BooleanField(default=True)  # True=o'zining ishi, False=boshqaning

    # Bajarilgan miqdor
    quantity = models.IntegerField(validators=[MinValueValidator(0)])
    date = models.DateField()

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.employee.name} - {self.tarification.name} - {self.quantity} dona"

    class Meta:
        db_table = 'daily_works'
        indexes = [
            models.Index(fields=['employee', 'date']),
            models.Index(fields=['tarification']),
        ]


class OrderGroup(models.Model):
    """TIkuv masteri"""
    order = models.ForeignKey('Orders', on_delete=models.PROTECT)
    submodel = models.ForeignKey('OrderSubModels', on_delete=models.PROTECT)
    group = models.ForeignKey(Group, on_delete=models.PROTECT)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_groups"


class OrderPrintingTimes(models.Model):
    """Konstruktor"""
    order = models.ForeignKey('Orders', on_delete=models.PROTECT)
    planned_time = models.DateTimeField()
    actual_time = models.DateTimeField()
    status = models.CharField(max_length=255)
    comment = models.CharField(max_length=255)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_printing_times"


class SpecificationCategory(models.Model):
    "Spesifikatsiya kategoriyasi "
    name = models.CharField(max_length=255)
    submodel = models.ForeignKey("OrderSubModels", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "specification_categories"


class PartSpecifications(models.Model):
    """Texnolog uchun spesifikatsiya qurish jarayoni """
    specification_category = models.ForeignKey("SpecificationCategory", on_delete=models.PROTECT)
    code = models.CharField(max_length=255)
    name = models.CharField(max_length=255)
    quantity = models.IntegerField()
    comment = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "part_specifications"


class OrderCuts(models.Model):
    "croy masters"

    order = models.ForeignKey('Orders', on_delete=models.PROTECT)
    specification_category = models.ForeignKey(SpecificationCategory, on_delete=models.PROTECT)
    user = models.ForeignKey('Employees', on_delete=models.PROTECT)
    quantity = models.IntegerField()
    status = models.BooleanField()
    cut_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "order_cuts"


class PackageOutcome(models.Model):
    order = models.ForeignKey('Orders', on_delete=models.PROTECT)
    package_size = models.IntegerField()
    package_quantity = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "package_outcomes"


class OtkOrderGroup(models.Model):
    """SiFAT NAZORATI """
    order_sub_model = models.ForeignKey("OrderSubModels", on_delete=models.PROTECT)
    group = models.ForeignKey(Group, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "otk_order_groups"


class QualityDescription(models.Model):
    """QANDAY TURALRI"""
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    description = models.TextField()

    class Meta:
        db_table = "quality_descriptions"


class QualityCheck(models.Model):
    """Bu quality check ni kiritiladi """
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    order_sub_model = models.ForeignKey("OrderSubModels", on_delete=models.PROTECT)
    status = models.BooleanField()
    image = models.ImageField(upload_to="quality_images/")
    comment = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "quality_checks"


class QualityChecksDescriptions(models.Model):
    quality_check = models.ForeignKey("QualityCheck", on_delete=models.PROTECT)
    quality_description = models.ForeignKey(QualityDescription, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "quality_checks_descriptions"


class Time(models.Model):
    """vaqt larni qushish uchun"""
    time = models.TimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "times"


class SewigOutputs(models.Model):
    order_submodel = models.ForeignKey("OrderSubModels", on_delete=models.PROTECT)
    quantity = models.IntegerField()
    time = models.ForeignKey(Time, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "sewing_outputs"


