from rest_framework import serializers

from oshxona.models import Product, Stock, PriceTracking, IncomeItem, Income, TransferItem, BranchTransfer, \
    RecipeIngredient, Recipe, CookedMeal, OutcomeItem, Outcome


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = '__all__'


class StockSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')
    branch_name = serializers.ReadOnlyField(source='branch.name')

    class Meta:
        model = Stock
        fields = ['id', 'branch', 'branch_name', 'product', 'product_name', 'quantity', 'last_updated']


class StockMovementSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    unit = serializers.CharField(source='product.unit', read_only=True)
    movement_type = serializers.CharField(read_only=True)
    date = serializers.DateTimeField(read_only=True)
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    price = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    document_number = serializers.CharField(read_only=True)

    class Meta:
        model = Stock
        fields = ['product_name', 'unit', 'movement_type', 'date', 'quantity', 'price', 'document_number']


class StockDetailSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source='product.name', read_only=True)
    unit = serializers.CharField(source='product.unit', read_only=True)
    current_price = serializers.SerializerMethodField()
    total_income = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    total_outcome = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    total_transfer_in = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    total_transfer_out = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)

    class Meta:
        model = Stock
        fields = ['id', 'product', 'product_name', 'unit', 'quantity', 'current_price',
                  'total_income', 'total_outcome', 'total_transfer_in', 'total_transfer_out']

    def get_current_price(self, obj):
        latest_price = PriceTracking.objects.filter(
            product=obj.product,
            branch=obj.branch
        ).order_by('-date').first()
        return latest_price.price if latest_price else 0


class PriceTrackingSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')
    recorded_by_name = serializers.ReadOnlyField(source='recorded_by.name')

    class Meta:
        model = PriceTracking
        fields = ['id', 'product', 'product_name', 'price', 'date', 'recorded_by', 'recorded_by_name']


class IncomeItemSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')
    # product_image = serializers.ReadOnlyField(source='product.img.url')
    total_price = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True, source='get_total_price')

    class Meta:
        model = IncomeItem
        fields = ['id', 'income', 'product', 'product_name', 'quantity', 'price', 'total_price']
        # read_only_fields = ['id', 'product_image']


class IncomeSerializer(serializers.ModelSerializer):
    incomeitems = IncomeItemSerializer(many=True, read_only=True)
    total_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True, source='get_total_amount')
    supplier_name = serializers.ReadOnlyField(source='supplier.name')
    branch_name = serializers.ReadOnlyField(source='branch.name')
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = Income
        fields = ['id', 'branch', 'number', 'branch_name', 'date', 'supplier', 'supplier_name',
                  'invoice_number', 'status', 'status_display', 'notes',
                  'created_at', 'updated_at', 'incomeitems', 'total_amount']
        read_only_fields = ['id', 'number', 'created_at', 'updated_at']


class IncomeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Income
        fields = ['branch', 'date', 'supplier', 'invoice_number', 'notes']


class IncomeItemCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomeItem
        fields = ['income', 'product', 'quantity', 'price']


class TransferItemSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')

    class Meta:
        model = TransferItem
        fields = ['id', 'transfer', 'product', 'product_name', 'quantity']


class BranchTransferSerializer(serializers.ModelSerializer):
    transferitems = TransferItemSerializer(many=True, read_only=True)
    from_branch_name = serializers.ReadOnlyField(source='from_branch.name')
    to_branch_name = serializers.ReadOnlyField(source='to_branch.name')
    created_by_name = serializers.ReadOnlyField(source='created_by.name')
    to_employee_name = serializers.ReadOnlyField(source='to_employee.name')
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = BranchTransfer
        fields = ['id', 'number', 'from_branch', 'from_branch_name', 'to_branch', 'to_branch_name',
                  'date', 'status', 'status_display', 'created_by', 'created_by_name',
                  'to_employee', 'to_employee_name', 'notes', 'created_at', 'updated_at',
                  'transferitems']
        read_only_fields = ['id', 'number'],

class BranchTransferCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = BranchTransfer
        fields = ['from_branch', 'to_branch', 'date', 'created_by', 'to_employee', 'notes']


class TransferItemCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TransferItem
        fields = ['transfer', 'product', 'quantity']


class RecipeIngredientSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')
    product_unit = serializers.ReadOnlyField(source='product.get_unit_display')

    class Meta:
        model = RecipeIngredient
        fields = ['id', 'recipe', 'product', 'product_name', 'product_unit', 'quantity']


class RecipeSerializer(serializers.ModelSerializer):
    recipeingredients = RecipeIngredientSerializer(many=True, read_only=True)
    created_by_name = serializers.ReadOnlyField(source='created_by.name')
    cost_per_serving = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True,
                                                source='get_cost_per_serving')

    class Meta:
        model = Recipe
        fields = ['id', 'branch','name', 'description', 'created_by', 'created_by_name',
                  'created_at', 'updated_at', 'recipeingredients', 'cost_per_serving']


class RecipeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Recipe
        fields = ['name', 'description', 'servings', 'created_by']


class RecipeIngredientCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecipeIngredient
        fields = ['recipe', 'product', 'quantity']


class CookedMealSerializer(serializers.ModelSerializer):
    recipe_name = serializers.ReadOnlyField(source='recipe.name')
    branch_name = serializers.ReadOnlyField(source='branch.name')
    cooked_by_name = serializers.ReadOnlyField(source='cooked_by.name')
    meal_type_display = serializers.ReadOnlyField(source='get_meal_type_display')

    class Meta:
        model = CookedMeal
        fields = ['id', 'date', 'branch', 'branch_name', 'meal_type', 'meal_type_display',
                  'recipe', 'recipe_name', 'servings', 'total_cost', 'cooked_by',
                  'cooked_by_name', 'cooked_at', 'notes', 'is_cooked']


class CookedMealCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = CookedMeal
        fields = ['date', 'branch', 'meal_type', 'recipe', 'servings', 'cooked_by', 'notes']


class OutcomeItemSerializer(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')

    class Meta:
        model = OutcomeItem
        fields = ['id', 'outcome', 'product', 'product_name', 'quantity']


class OutcomeSerializer(serializers.ModelSerializer):
    outcomeitems = OutcomeItemSerializer(many=True, read_only=True)
    branch_name = serializers.ReadOnlyField(source='branch.name')
    created_by_name = serializers.ReadOnlyField(source='created_by.name')
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = Outcome
        fields = ['id', 'branch', 'branch_name', 'date', 'description',
                  'status', 'status_display', 'created_by', 'created_by_name',
                  'created_at', 'outcomeitems']


class OutcomeCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Outcome
        fields = ['branch', 'date', 'description', 'created_by']


class OutcomeItemCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutcomeItem
        fields = ['outcome', 'product', 'quantity']

class IncomeItemSerializer2(serializers.ModelSerializer):
    product_name = serializers.ReadOnlyField(source='product.name')
    product_image = serializers.SerializerMethodField()
    total_price = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True, source='get_total_price')

    class Meta:
        model = IncomeItem
        fields = ['id', 'income', 'product', 'product_name', 'quantity', 'price', 'product_image', 'total_price']
        read_only_fields = ['id', 'product_image']

    def get_product_image(self, obj):
        """
        Safely get product image URL or return None if no image exists
        """
        try:
            # Check if img exists and has a URL
            return obj.product.img.url if obj.product.img else None
        except (AttributeError, ValueError):
            # Handle cases where img is not set or accessible
            return None


class IncomeSerializer2(serializers.ModelSerializer):
    incomeitems = IncomeItemSerializer2(many=True, read_only=True)
    total_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True, source='get_total_amount')
    supplier_name = serializers.ReadOnlyField(source='supplier.name')
    branch_name = serializers.ReadOnlyField(source='branch.name')
    status_display = serializers.ReadOnlyField(source='get_status_display')

    class Meta:
        model = Income
        fields = ['id', 'branch', 'number', 'branch_name', 'date', 'supplier', 'supplier_name',
                  'invoice_number', 'status', 'status_display', 'notes',
                  'created_at', 'updated_at', 'incomeitems', 'total_amount']
        read_only_fields = ['id', 'number', 'created_at', 'updated_at']


class TransferItemSerializer2(serializers.ModelSerializer):
    product_name = serializers.SerializerMethodField()

    def get_product_name(self, obj):
        return obj.product.name if obj.product else None

    class Meta:
        model = TransferItem
        fields = ['id', 'transfer', 'product', 'product_name', 'quantity']


class BranchTransferSerializer2(serializers.ModelSerializer):
    transferitems = serializers.SerializerMethodField()
    from_branch_name = serializers.SerializerMethodField()
    to_branch_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    to_employee_name = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()

    def get_transferitems(self, obj):
        items = TransferItem.objects.filter(transfer=obj)
        return TransferItemSerializer2(items, many=True).data

    def get_from_branch_name(self, obj):
        return obj.from_branch.name if obj.from_branch else None

    def get_to_branch_name(self, obj):
        return obj.to_branch.name if obj.to_branch else None

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None

    def get_to_employee_name(self, obj):
        return obj.to_employee.name if obj.to_employee else None

    def get_status_display(self, obj):
        return obj.get_status_display()

    class Meta:
        model = BranchTransfer
        fields = ['id', 'number', 'from_branch', 'from_branch_name', 'to_branch', 'to_branch_name',
                  'date', 'status', 'status_display', 'created_by', 'created_by_name',
                  'to_employee', 'to_employee_name', 'notes', 'created_at', 'updated_at',
                  'transferitems']