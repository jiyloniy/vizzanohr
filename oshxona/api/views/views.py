import time
from datetime import timedelta, datetime
from decimal import Decimal
from idlelib.iomenu import errors

from django.db import transaction
from django.db.models import Sum, F, Count, Max, Min, Avg
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import KitchenRole
from authenticate.utils import PHPJWTAuthentication
from oshxona.api.response import ApiResponse
from oshxona.api.serializers.serializer import IncomeSerializer, ProductSerializer, IncomeItemSerializer, \
    BranchTransferSerializer, TransferItemSerializer, RecipeSerializer, RecipeIngredientSerializer, CookedMealSerializer
from oshxona.api.validators.validator import IncomeValidator
from oshxona.models import Income, Product, IncomeItem, Stock, BranchTransfer, TransferItem, Recipe, RecipeIngredient, \
    CookedMeal, PriceTracking, OutcomeItem, Outcome


class BaseKitchenView(APIView):
    permission_classes = [KitchenRole]
    authentication_classes = [PHPJWTAuthentication]


class ProductView(BaseKitchenView):
    def get(self, request, pk=None):
        try:
            if pk:
                product = get_object_or_404(Product, pk=pk)
                serializer = ProductSerializer(product)
                return ApiResponse.success(serializer.data)
            else:
                products = Product.objects.all()
                serializer = ProductSerializer(products, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        try:
            serializer = ProductSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data)
            else:
                return ApiResponse.error(serializer.errors, status=400)
        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        if not pk:
            return ApiResponse.error("Product id is required", status=400)
        try:
            product = get_object_or_404(Product, pk=pk)
            serializer = ProductSerializer(product, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data)
            else:
                return ApiResponse.error(serializer.errors, status=400)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        try:
            product = get_object_or_404(Product, pk=pk)
            product.is_active = False
            product.save()
            return ApiResponse.success({"message": "Product deleted"})
        except Exception as e:
            return ApiResponse.error(str(e))


class IncomeView(BaseKitchenView):
    def get(self, request, pk=None):
        try:
            if pk:
                income = get_object_or_404(Income, pk=pk)
                serializer = IncomeSerializer(income)
                return ApiResponse.success(serializer.data)
            else:
                incomes = Income.objects.all()
                serializer = IncomeSerializer(incomes, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        try:
            with transaction.atomic():
                # Get data from request
                data = request.data
                data['branch'] = request.branch_id
                data['supplier'] = request.user.employee.id

                validator = IncomeValidator()
                erors = validator.validate_income_creation(data)
                if not errors :
                    return ApiResponse.error(erors, status=400)
                print(1)
                items_data = data.pop('items', [])

                # Validate if items exist
                if not items_data:
                    return ApiResponse.error("Kirim elementlari kiritilishi shart", status=400)



                serializer = IncomeSerializer(data=data)

                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Save income
                income = serializer.save()

                # Process income items
                items_to_create = []

                for item in items_data:
                    item['income'] = income.id
                    erors = validator.validate_income_item(item)
                    print(2)
                    if not errors:
                        return ApiResponse.error(erors, status=400)
                    print(3)
                    item_serializer = IncomeItemSerializer(data=item)
                    if item_serializer.is_valid():
                        items_to_create.append(IncomeItem(**item_serializer.validated_data))
                    else:
                        raise ValueError(f"Noto'g'ri ma'lumot: {item_serializer.errors}")

                # Bulk create all items
                IncomeItem.objects.bulk_create(items_to_create)

                # If auto_complete flag is set, complete the income
                if data.get('auto_complete', False):
                    income.complete()

                # Return the created income with its items
                response_serializer = IncomeSerializer(income)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def patch(self, request, pk):
        try:
            with transaction.atomic():
                # Get the income instance
                income = get_object_or_404(Income, pk=pk)

                # Get the current status before update
                old_status = income.status

                # Update income with partial data
                serializer = IncomeSerializer(income, data=request.data, partial=True)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Get the new status
                new_status = request.data.get('status', old_status)

                # Handle status transitions
                if old_status != new_status:
                    # Cannot modify if already CANCELLED
                    if old_status == 'CANCELLED':
                        return ApiResponse.error("Bekor qilingan kirimni o'zgartirib bo'lmaydi", status=400)

                    # Handle completion
                    if new_status == 'COMPLETED':
                        if old_status != 'DRAFT':
                            return ApiResponse.error("Faqat qoralama holatidagi kirimni yakunlash mumkin", status=400)
                        try:
                            income.complete()
                        except ValueError as e:
                            return ApiResponse.error(str(e), status=400)

                    # Handle cancellation
                    elif new_status == 'CANCELLED':
                        if old_status == 'COMPLETED':
                            # Reverse stock changes for completed income
                            try:
                                for item in income.incomeitems.all():
                                    stock = Stock.objects.get(
                                        branch=income.branch,
                                        product=item.product
                                    )
                                    if stock.quantity < item.quantity:
                                        raise ValueError(
                                            f"{item.product.name} uchun yetarli mahsulot mavjud emas. "
                                            f"Mavjud: {stock.quantity}, Kerak: {item.quantity}"
                                        )
                                    stock.quantity -= item.quantity
                                    stock.save()
                            except Stock.DoesNotExist:
                                raise ValueError(f"Ombor ma'lumotlari topilmadi")
                        elif old_status != 'DRAFT':
                            return ApiResponse.error("Faqat qoralama yoki yakunlangan kirimni bekor qilish mumkin",
                                                     status=400)

                # Save the changes
                income = serializer.save()

                # Return updated income
                response_serializer = IncomeSerializer(income)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)


class BranchTransferView(BaseKitchenView):
    def get(self, request, pk=None):
        try:
            if pk:
                transfer = get_object_or_404(BranchTransfer, pk=pk)
                serializer = BranchTransferSerializer(transfer)
                return ApiResponse.success(serializer.data)
            else:
                transfers = BranchTransfer.objects.all()
                serializer = BranchTransferSerializer(transfers, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        try:
            with transaction.atomic():
                # Get data from request
                data = request.data
                items_data = data.pop('items', [])

                # Validate if items exist
                if not items_data:
                    return ApiResponse.error("O'tkazma elementlari kiritilishi shart", status=400)

                # Set default values
                data['status'] = 'DRAFT'
                data['created_by'] = request.user.employee.id

                # Create transfer serializer
                serializer = BranchTransferSerializer(data=data)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Save transfer
                transfer = serializer.save()

                # Process transfer items
                items_to_create = []
                for item in items_data:
                    item['transfer'] = transfer.id
                    item_serializer = TransferItemSerializer(data=item)
                    if item_serializer.is_valid():
                        # Check if source branch has enough stock
                        stock = Stock.objects.filter(
                            branch=transfer.from_branch,
                            product_id=item['product']
                        ).first()

                        if not stock or stock.quantity < item['quantity']:
                            raise ValueError(
                                f"Mahsulot ID {item['product']} uchun yetarli mahsulot mavjud emas. "
                                f"Mavjud: {stock.quantity if stock else 0}, Kerak: {item['quantity']}"
                            )

                        items_to_create.append(TransferItem(**item_serializer.validated_data))
                    else:
                        raise ValueError(f"Noto'g'ri ma'lumot: {item_serializer.errors}")

                # Bulk create all items
                TransferItem.objects.bulk_create(items_to_create)

                # If auto_complete flag is set, complete the transfer
                if data.get('auto_complete', False):
                    transfer.complete()

                # Return the created transfer with its items
                response_serializer = BranchTransferSerializer(transfer)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def patch(self, request, pk):
        try:
            with transaction.atomic():
                # Get the transfer instance
                transfer = get_object_or_404(BranchTransfer, pk=pk)

                # Get the current status before update
                old_status = transfer.status

                # Update transfer with partial data
                serializer = BranchTransferSerializer(transfer, data=request.data, partial=True)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Get the new status
                new_status = request.data.get('status', old_status)

                # Handle status transitions
                if old_status != new_status:
                    # Cannot modify if already CANCELLED
                    if old_status == 'CANCELLED':
                        return ApiResponse.error("Bekor qilingan o'tkazmani o'zgartirib bo'lmaydi", status=400)

                    # Handle completion
                    if new_status == 'COMPLETED':
                        if old_status != 'DRAFT':
                            return ApiResponse.error("Faqat qoralama holatidagi o'tkazmani yakunlash mumkin",
                                                     status=400)
                        try:
                            transfer.complete()
                        except ValueError as e:
                            return ApiResponse.error(str(e), status=400)

                    # Handle cancellation
                    elif new_status == 'CANCELLED':
                        if old_status == 'COMPLETED':
                            return ApiResponse.error("Yakunlangan o'tkazmani bekor qilish mumkin emas", status=400)
                            # Reverse stock changes for completed transfer
                            # try:
                            #     for item in transfer.transferitems.all():
                            #         # Return stock to source branch
                            #         from_stock = Stock.objects.get(
                            #             branch=transfer.from_branch,
                            #             product=item.product
                            #         )
                            #         from_stock.quantity += item.quantity
                            #         from_stock.save()

                            # except Stock.DoesNotExist:
                            #     raise ValueError(f"Ombor ma'lumotlari topilmadi")
                        elif old_status != 'DRAFT':
                            return ApiResponse.error("Faqat qoralama yoki yakunlangan o'tkazmani bekor qilish mumkin",
                                                     status=400)

                # Save the changes
                transfer = serializer.save()

                # Return updated transfer
                response_serializer = BranchTransferSerializer(transfer)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def delete(self, request, pk):
        """
        Delete a branch transfer.
        """

        try:
            with transaction.atomic():
                transfer = get_object_or_404(BranchTransfer, pk=pk)

                # Only allow deletion of DRAFT transfers
                if transfer.status != 'DRAFT':
                    return ApiResponse.error(
                        "Faqat qoralama holatidagi o'tkazmani o'chirish mumkin. Yakunlangan o'tkazmani bekor qiling.",
                        status=400
                    )

                transfer.delete()
                return ApiResponse.success({"message": "O'tkazma muvaffaqiyatli o'chirildi"})

        except Exception as e:
            return ApiResponse.error(str(e), status=500)


class RecipeView(BaseKitchenView):
    def get(self, request, pk=None):
        try:
            branch = request.user.employee.branch

            # Bitta retsept ma'lumotini olish
            if pk:
                recipe = get_object_or_404(Recipe, id=pk)
                if recipe.branch != branch:
                    return ApiResponse.error("Sizda ushbu retseptdan foydalanish huquqi yo'q")

                # Retsept ingredientlari va ombordagi qoldiqlar
                ingredients_analysis = []
                max_possible_servings = float('inf')
                missing_ingredients = []
                low_stock_ingredients = []

                # O'rtacha kunlik tayyorlash (so'nggi 30 kun)
                last_month = timezone.now() - timedelta(days=30)
                avg_daily_servings = CookedMeal.objects.filter(
                    recipe=recipe,
                    branch=branch,
                    date__gte=last_month,
                    is_cooked=True
                ).aggregate(
                    avg_servings=Avg('servings')
                )['avg_servings'] or 0

                target_servings = avg_daily_servings * 7  # Bir haftalik zahira

                for ingredient in recipe.recipeingredients.all():
                    # Ombordagi qoldiqni tekshirish
                    stock = Stock.objects.filter(
                        branch=branch,
                        product=ingredient.product
                    ).first()

                    stock_quantity = stock.quantity if stock else 0
                    required_per_serving = ingredient.quantity

                    # Bu mahsulotdan necha porsiya tayyorlash mumkinligi
                    possible_servings = int(stock_quantity / required_per_serving) if required_per_serving > 0 else 0

                    # Mahsulot narxini olish
                    latest_price = PriceTracking.objects.filter(
                        branch=branch,
                        product=ingredient.product
                    ).order_by('-date').first()

                    current_price = latest_price.price if latest_price else 0

                    # Bir haftalik zahira uchun kerakli miqdor
                    required_for_target = required_per_serving * target_servings

                    # Status va tavsiyalar
                    status = "Yetarli"
                    recommendation = ""

                    if stock_quantity == 0:
                        status = "Mavjud emas"
                        recommendation = f"Zudlik bilan {required_for_target} {ingredient.product.unit} sotib olish kerak"
                        missing_ingredients.append({
                            'product_name': ingredient.product.name,
                            'required_quantity': required_for_target,
                            'unit': ingredient.product.unit
                        })
                    elif possible_servings < target_servings:
                        status = "Kam qolgan"
                        needed_quantity = required_for_target - stock_quantity
                        recommendation = f"Yana {needed_quantity} {ingredient.product.unit} sotib olish kerak"
                        low_stock_ingredients.append({
                            'product_name': ingredient.product.name,
                            'current_quantity': stock_quantity,
                            'needed_quantity': needed_quantity,
                            'unit': ingredient.product.unit
                        })

                    # Eng kam porsiyani aniqlash
                    if possible_servings < max_possible_servings:
                        max_possible_servings = possible_servings

                    ingredients_analysis.append({
                        'product_name': ingredient.product.name,
                        'unit': ingredient.product.unit,
                        'required_per_serving': required_per_serving,
                        'stock_quantity': stock_quantity,
                        'possible_servings': possible_servings,
                        'current_price': current_price,
                        'cost_per_serving': round(required_per_serving * current_price, 2),
                        'status': status,
                        'recommendation': recommendation,
                        'days_remaining': round(possible_servings / avg_daily_servings,
                                                1) if avg_daily_servings > 0 else None
                    })

                # Qolgan mahsulotlar necha kunga yetishi
                days_remaining = round(max_possible_servings / avg_daily_servings, 1) if avg_daily_servings > 0 else 0

                # Umumiy status
                if missing_ingredients:
                    overall_status = "Tayyorlab bo'lmaydi"
                    overall_recommendation = "Ba'zi mahsulotlar umuman yo'q, zudlik bilan xarid qilish kerak"
                elif low_stock_ingredients:
                    overall_status = "Kam qolgan"
                    overall_recommendation = "Ba'zi mahsulotlar kam qolgan, tez orada xarid qilish kerak"
                elif days_remaining < 7:
                    overall_status = "Diqqat"
                    overall_recommendation = "Bir haftalik zahira uchun yetarli emas"
                else:
                    overall_status = "Yaxshi"
                    overall_recommendation = "Barcha mahsulotlar yetarli miqdorda mavjud"

                recipe_data = {
                    'id': recipe.id,
                    'name': recipe.name,
                    'description': recipe.description,
                    'status': overall_status,
                    'recommendation': overall_recommendation,
                    'current_stats': {
                        'max_possible_servings': max_possible_servings,
                        'avg_daily_servings': round(avg_daily_servings, 1),
                        'days_remaining': days_remaining,
                        'target_servings': round(target_servings, 1)
                    },
                    'ingredients_analysis': ingredients_analysis,
                    'total_cost_per_serving': sum(item['cost_per_serving'] for item in ingredients_analysis),
                    'missing_ingredients': missing_ingredients,
                    'low_stock_ingredients': low_stock_ingredients
                }

                return ApiResponse.success(recipe_data)

            # Barcha retseptlar ro'yxati
            else:
                recipes = Recipe.objects.filter(branch=branch)
                recipes_list = []
                last_month = timezone.now() - timedelta(days=30)
                for recipe in recipes:
                    # Status tekshirish
                    missing_count = 0
                    low_stock_count = 0
                    min_possible_servings = float('inf')
                    total_cost = 0

                    # O'rtacha kunlik tayyorlash
                    avg_daily_servings = CookedMeal.objects.filter(
                        recipe=recipe,
                        branch=branch,
                        date__gte=last_month,
                        is_cooked=True
                    ).aggregate(
                        avg_servings=Avg('servings')
                    )['avg_servings'] or 0

                    target_servings = avg_daily_servings * 7  # Bir haftalik zahira

                    for ingredient in recipe.recipeingredients.all():
                        stock = Stock.objects.filter(
                            branch=branch,
                            product=ingredient.product
                        ).first()

                        stock_quantity = stock.quantity if stock else 0
                        required_per_serving = ingredient.quantity

                        possible_servings = int(
                            stock_quantity / required_per_serving) if required_per_serving > 0 else 0

                        if stock_quantity == 0:
                            missing_count += 1
                        elif possible_servings < target_servings:
                            low_stock_count += 1

                        if possible_servings < min_possible_servings:
                            min_possible_servings = possible_servings

                        # Narxni qo'shish
                        latest_price = PriceTracking.objects.filter(
                            branch=branch,
                            product=ingredient.product
                        ).order_by('-date').first()

                        if latest_price:
                            total_cost += ingredient.quantity * latest_price.price

                    # Status aniqlash
                    if missing_count > 0:
                        status = "Tayyorlab bo'lmaydi"
                    elif low_stock_count > 0:
                        status = "Kam qolgan"
                    elif min_possible_servings < target_servings:
                        status = "Diqqat"
                    else:
                        status = "Yaxshi"

                    recipes_list.append({
                        'id': recipe.id,
                        'name': recipe.name,
                        'status': status,
                        'possible_servings': min_possible_servings if min_possible_servings != float('inf') else 0,
                        'target_servings': round(target_servings, 1),
                        'cost_per_serving': round(total_cost, 2),
                        'missing_ingredients_count': missing_count,
                        'low_stock_ingredients_count': low_stock_count
                    })

                return ApiResponse.success(recipes_list)

        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        """
        Yangi retsept qo'shish
        """
        try:
            with transaction.atomic():
                # Get data from request
                data = request.data
                ingredients_data = data.pop('ingredients', [])

                # Validate if ingredients exist
                if not ingredients_data:
                    return ApiResponse.error("Retsept tarkibidagi mahsulotlar kiritilishi shart", status=400)

                # Set default values
                data['created_by'] = request.user.employee.id
                data['branch'] = request.user.employee.branch.id

                # Create recipe serializer
                serializer = RecipeSerializer(data=data)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Save recipe
                recipe = serializer.save()

                # Process recipe ingredients
                ingredients_to_create = []
                for ingredient in ingredients_data:
                    ingredient['recipe'] = recipe.id
                    ingredient_serializer = RecipeIngredientSerializer(data=ingredient)
                    if ingredient_serializer.is_valid():
                        # Check if product exists
                        if not Product.objects.filter(id=ingredient['product']).exists():
                            raise ValueError(f"Mahsulot ID {ingredient['product']} topilmadi")

                        ingredients_to_create.append(RecipeIngredient(**ingredient_serializer.validated_data))
                    else:
                        raise ValueError(f"Noto'g'ri ma'lumot: {ingredient_serializer.errors}")

                # Bulk create all ingredients
                RecipeIngredient.objects.bulk_create(ingredients_to_create)

                # Return the created recipe with its ingredients
                response_serializer = RecipeSerializer(recipe)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def patch(self, request, pk):
        """
        Retseptni yangilash
        """
        try:
            with transaction.atomic():
                # Get the recipe instance
                recipe = get_object_or_404(Recipe, pk=pk)

                # Check if user has permission to edit this recipe
                if recipe.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu retseptni tahrirlash huquqi yo'q", status=403)

                # Get data from request
                data = request.data
                ingredients_data = data.pop('ingredients', None)

                # Update recipe with partial data
                serializer = RecipeSerializer(recipe, data=data, partial=True)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Save recipe updates
                recipe = serializer.save()

                # Update ingredients if provided
                if ingredients_data is not None:
                    # Validate if ingredients exist
                    if not ingredients_data:
                        return ApiResponse.error("Retsept tarkibidagi mahsulotlar kiritilishi shart", status=400)

                    # Delete existing ingredients
                    recipe.recipeingredients.all().delete()

                    # Create new ingredients
                    ingredients_to_create = []
                    for ingredient in ingredients_data:
                        ingredient['recipe'] = recipe.id
                        ingredient_serializer = RecipeIngredientSerializer(data=ingredient)
                        if ingredient_serializer.is_valid():
                            # Check if product exists
                            if not Product.objects.filter(id=ingredient['product']).exists():
                                raise ValueError(f"Mahsulot ID {ingredient['product']} topilmadi")

                            ingredients_to_create.append(RecipeIngredient(**ingredient_serializer.validated_data))
                        else:
                            raise ValueError(f"Noto'g'ri ma'lumot: {ingredient_serializer.errors}")

                    # Bulk create all ingredients
                    RecipeIngredient.objects.bulk_create(ingredients_to_create)

                # Return updated recipe
                response_serializer = RecipeSerializer(recipe)
                return ApiResponse.success(response_serializer.data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def delete(self, request, pk):
        """
        Retseptni o'chirish
        """
        try:
            with transaction.atomic():
                recipe = get_object_or_404(Recipe, pk=pk)

                # Check if user has permission to delete this recipe
                if recipe.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu retseptni o'chirish huquqi yo'q", status=403)

                # Check if recipe is used in any cooked meals
                if CookedMeal.objects.filter(recipe=recipe).exists():
                    return ApiResponse.error("Ushbu retsept taomlar tarixida mavjud, o'chirib bo'lmaydi", status=400)

                recipe.delete()
                return ApiResponse.success({"message": "Retsept muvaffaqiyatli o'chirildi"})

        except Exception as e:
            return ApiResponse.error(str(e), status=500)


class StockView(BaseKitchenView):
    def get(self, request, pk=None):
        """
        Ombor ma'lumotlarini olish
        
        URL parametrlari:
            - action: movements, details, low_stock, analytics
            - product_id: Mahsulot ID si
            - min_quantity: Minimal miqdor (low_stock uchun)
        """
        try:
            action = request.GET.get('action')
            branch = request.user.employee.branch

            # Agar mahsulot ID berilgan bo'lsa
            if pk:
                stock = get_object_or_404(Stock, id=pk, branch=branch)

                # Mahsulot harakatlari
                if action == 'movements':
                    movements = []

                    # Kirimlar
                    incomes = IncomeItem.objects.filter(
                        income__branch=branch,
                        product=stock.product,
                        income__status='COMPLETED'
                    ).select_related('income')

                    for item in incomes:
                        movements.append({
                            'product_name': stock.product.name,
                            'movement_type': 'Kirim',
                            'date': item.income.date,
                            'quantity': item.quantity,
                            'price': item.price,
                            'document_number': item.income.number
                        })

                    # Chiqimlar
                    outcomes = OutcomeItem.objects.filter(
                        outcome__branch=branch,
                        product=stock.product,
                        outcome__status='COMPLETED'
                    ).select_related('outcome')

                    for item in outcomes:
                        movements.append({
                            'product_name': stock.product.name,
                            'movement_type': 'Chiqim',
                            'date': item.outcome.date,
                            'quantity': -item.quantity,
                            'price': item.get_last_price(),
                            'document_number': f"Chiqim-{item.outcome.id}"
                        })

                    # Sort by date
                    movements.sort(key=lambda x: x['date'], reverse=True)
                    return ApiResponse.success(movements)

                # Mahsulot tafsilotlari
                elif action == 'details':
                    # Calculate totals
                    total_income = IncomeItem.objects.filter(
                        income__branch=branch,
                        product=stock.product,
                        income__status='COMPLETED'
                    ).aggregate(total=Sum('quantity'))['total'] or 0

                    total_outcome = OutcomeItem.objects.filter(
                        outcome__branch=branch,
                        product=stock.product,
                        outcome__status='COMPLETED'
                    ).aggregate(total=Sum('quantity'))['total'] or 0

                    # Get latest price
                    latest_price = PriceTracking.objects.filter(
                        product=stock.product,
                        branch=branch
                    ).order_by('-date').first()

                    return ApiResponse.success({
                        'product_name': stock.product.name,
                        'unit': stock.product.unit,
                        'current_quantity': stock.quantity,
                        'current_price': latest_price.price if latest_price else 0,
                        'total_income': total_income,
                        'total_outcome': total_outcome
                    })

                return ApiResponse.success({
                    'product_name': stock.product.name,
                    'unit': stock.product.unit,
                    'quantity': stock.quantity
                })

            # Umumiy ro'yxat va boshqa funksiyalar
            else:
                # Kam qolgan mahsulotlar
                if action == 'low_stock':
                    min_quantity = Decimal(request.GET.get('min_quantity', '10'))
                    stocks = Stock.objects.filter(
                        branch=branch,
                        quantity__lte=min_quantity
                    ).select_related('product')

                    return ApiResponse.success([{
                        'product_name': stock.product.name,
                        'unit': stock.product.unit,
                        'quantity': stock.quantity
                    } for stock in stocks])

                # Statistika
                elif action == 'analytics':
                    # Eng ko'p ishlatilgan mahsulotlar (so'nggi 30 kun)
                    last_month = timezone.now() - timedelta(days=30)
                    top_used = OutcomeItem.objects.filter(
                        outcome__branch=branch,
                        outcome__status='COMPLETED',
                        outcome__date__gte=last_month
                    ).values('product__name').annotate(
                        total_quantity=Sum('quantity')
                    ).order_by('-total_quantity')[:5]

                    # Narxi o'zgargan mahsulotlar
                    price_changes = PriceTracking.objects.filter(
                        branch=branch
                    ).values('product__name').annotate(
                        old_price=F('price'),
                        current_price=F('price')
                    ).filter(current_price__gt=F('old_price')).order_by('-current_price')[:5]

                    return ApiResponse.success({
                        'top_used_products': list(top_used),
                        'price_changed_products': list(price_changes)
                    })

                # Barcha mahsulotlar ro'yxati
                else:
                    product_id = request.GET.get('product_id')
                    queryset = Stock.objects.filter(branch=branch)

                    if product_id:
                        queryset = queryset.filter(product_id=product_id)

                    stocks = queryset.select_related('product')
                    return ApiResponse.success([{
                        'id': stock.id,
                        'product_name': stock.product.name,
                        'unit': stock.product.unit,
                        'quantity': stock.quantity
                    } for stock in stocks])

        except Exception as e:
            return ApiResponse.error(str(e))


class CookedMealView(BaseKitchenView):
    def get(self, request, pk=None):
        """
        Tayyorlangan taomlarni olish
        """
        try:
            if pk:
                meal = get_object_or_404(CookedMeal, pk=pk)
                if meal.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu taomni ko'rish huquqi yo'q", status=403)
                serializer = CookedMealSerializer(meal)
                return ApiResponse.success(serializer.data)
            else:
                meals = CookedMeal.objects.filter(branch=request.user.employee.branch)
                serializer = CookedMealSerializer(meals, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        """
        Yangi taom qo'shish (tayyorlanmagan holatda)
        """
        try:
            with transaction.atomic():
                data = request.data
                data['branch'] = request.user.employee.branch.id
                data['cooked_by'] = request.user.employee.id

                # Validate and create cooked meal
                serializer = CookedMealSerializer(data=data)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Get recipe and validate access
                recipe = Recipe.objects.get(id=data['recipe'])
                if recipe.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu retseptdan foydalanish huquqi yo'q", status=403)

                servings = Decimal(str(data['servings']))
                if servings <= 0:
                    return ApiResponse.error("Porsiya soni noto'g'ri kiritilgan", status=400)

                # Save meal without cooking
                meal = serializer.save(is_cooked=False)
                return ApiResponse.success(CookedMealSerializer(meal).data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def confirm_cooking(self, request, pk):
        """
        Taomni tayyorlash va mahsulotlarni ombordan chiqarish
        """
        try:
            with transaction.atomic():
                meal = get_object_or_404(CookedMeal, pk=pk)

                # Check permissions
                if meal.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu taomni tasdiqlash huquqi yo'q", status=403)

                # Check if already cooked
                if meal.is_cooked:
                    return ApiResponse.error("Bu taom allaqachon tayyorlangan", status=400)

                recipe = meal.recipe
                servings = meal.servings

                # Calculate required ingredients and check stock
                required_ingredients = []
                total_cost = Decimal('0')

                for ingredient in recipe.recipeingredients.all():
                    required_quantity = ingredient.quantity * servings

                    # Check stock availability
                    stock = Stock.objects.filter(
                        branch=request.user.employee.branch,
                        product=ingredient.product
                    ).first()

                    if not stock or stock.quantity < required_quantity:
                        raise ValueError(
                            f"{ingredient.product.name} uchun yetarli mahsulot mavjud emas. "
                            f"Kerak: {required_quantity}, Mavjud: {stock.quantity if stock else 0}"
                        )

                    # Get latest price for cost calculation
                    latest_price = PriceTracking.objects.filter(
                        product=ingredient.product,
                        branch=request.user.employee.branch
                    ).order_by('-date').first()

                    if not latest_price:
                        raise ValueError(f"{ingredient.product.name} uchun narx ma'lumoti topilmadi")

                    ingredient_cost = latest_price.price * required_quantity
                    total_cost += ingredient_cost

                    required_ingredients.append({
                        'product': ingredient.product,
                        'quantity': required_quantity,
                        'cost': ingredient_cost
                    })

                # Create outcome record
                outcome_data = {
                    'branch': request.user.employee.branch,
                    'date': timezone.now(),
                    'description': f"{meal.get_meal_type_display()} uchun {recipe.name} tayyorlandi",
                    'created_by': request.user.employee,
                    'status': 'DRAFT'
                }

                outcome = Outcome.objects.create(**outcome_data)

                # Create outcome items and update stock
                for ingredient in required_ingredients:
                    # Create outcome item
                    OutcomeItem.objects.create(
                        outcome=outcome,
                        product=ingredient['product'],
                        quantity=ingredient['quantity']
                    )

                    # Update stock
                    stock = Stock.objects.get(
                        branch=request.user.employee.branch,
                        product=ingredient['product']
                    )
                    stock.quantity -= ingredient['quantity']
                    stock.save()

                # Complete the outcome
                outcome.status = 'COMPLETED'
                outcome.save()

                # Update meal
                meal.is_cooked = True
                meal.total_cost = total_cost
                meal.save()

                return ApiResponse.success(CookedMealSerializer(meal).data)

        except ValueError as e:
            return ApiResponse.error(str(e), status=400)
        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def patch(self, request, pk):
        """
        Taom ma'lumotlarini yangilash
        """
        try:
            with transaction.atomic():
                meal = get_object_or_404(CookedMeal, pk=pk)

                # Check permissions
                if meal.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu taomni tahrirlash huquqi yo'q", status=403)

                # Cannot modify cooked meals
                if meal.is_cooked:
                    return ApiResponse.error("Tayyorlangan taomni o'zgartirib bo'lmaydi", status=400)

                # Update meal
                serializer = CookedMealSerializer(meal, data=request.data, partial=True)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                meal = serializer.save()
                return ApiResponse.success(CookedMealSerializer(meal).data)

        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def delete(self, request, pk):
        """
        Taomni o'chirish
        """
        try:
            with transaction.atomic():
                meal = get_object_or_404(CookedMeal, pk=pk)

                # Check permissions
                if meal.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu taomni o'chirish huquqi yo'q", status=403)

                # Cannot delete cooked meals
                if meal.is_cooked:
                    return ApiResponse.error("Tayyorlangan taomni o'chirib bo'lmaydi", status=400)

                meal.delete()
                return ApiResponse.success({"message": "Taom muvaffaqiyatli o'chirildi"})

        except Exception as e:
            return ApiResponse.error(str(e), status=500)


class PriceTrackingView(BaseKitchenView):
    def get(self, request, pk=None):
        """
        Narxlar tarixi va joriy narxlarni olish
        
        URL parametrlari:
            - action: history, analytics
            - product_id: Mahsulot ID si
            - date_from: Boshlanish sanasi (YYYY-MM-DD)
            - date_to: Tugash sanasi (YYYY-MM-DD)
        """
        try:
            action = request.GET.get('action')
            branch = request.user.employee.branch

            # Bitta narx ma'lumotini olish
            if pk:
                price = get_object_or_404(PriceTracking, id=pk, branch=branch)
                return ApiResponse.success({
                    'id': price.id,
                    'product_name': price.product.name,
                    'price': price.price,
                    'date': price.date,
                    'recorded_by': price.recorded_by.name if price.recorded_by else None,
                })

            # Narxlar tarixi
            if action == 'history':
                product_id = request.GET.get('product_id')
                date_from = request.GET.get('date_from')
                date_to = request.GET.get('date_to')

                queryset = PriceTracking.objects.filter(branch=branch)

                if product_id:
                    queryset = queryset.filter(product_id=product_id)
                if date_from:
                    queryset = queryset.filter(date__gte=date_from)
                if date_to:
                    queryset = queryset.filter(date__lte=date_to)

                prices = queryset.select_related('product', 'recorded_by').order_by('-date')

                return ApiResponse.success([{
                    'id': price.id,
                    'product_name': price.product.name,
                    'price': price.price,
                    'old_price': price.price,
                    'change_percentage': 0,
                    'date': price.date,
                    'recorded_by': price.recorded_by.name if price.recorded_by else None,

                } for price in prices])

            # Narx statistikasi
            elif action == 'analytics':
                # O'rtacha narx o'zgarishi (so'nggi 30 kun)
                last_month = timezone.now() - timedelta(days=30)
                price_changes = PriceTracking.objects.filter(
                    branch=branch,
                    date__gte=last_month
                ).values('product__name').annotate(
                    avg_price=Sum('price') / Count('id'),
                    max_price=Max('price'),
                    min_price=Min('price'),
                    price_count=Count('id')
                ).filter(price_count__gt=1)

                # Eng ko'p narxi o'zgargan mahsulotlar
                top_changed = PriceTracking.objects.filter(
                    branch=branch
                ).values('product__name').annotate(
                    change_count=Count('id')
                ).order_by('-change_count')[:5]

                return ApiResponse.success({
                    'price_changes': list(price_changes),
                    'top_changed_products': list(top_changed)
                })

            # Joriy narxlar ro'yxati
            else:
                product_id = request.GET.get('product_id')
                current_prices = []

                # Get all products in stock
                products = Product.objects.filter(
                    stock__branch=branch
                ).distinct()

                if product_id:
                    products = products.filter(id=product_id)

                for product in products:
                    latest_price = PriceTracking.objects.filter(
                        branch=branch,
                        product=product
                    ).order_by('-date').first()

                    if latest_price:
                        current_prices.append({
                            'product_name': product.name,
                            'unit': product.unit,
                            'current_price': latest_price.price,
                            'last_updated': latest_price.date
                        })

                return ApiResponse.success(current_prices)

        except Exception as e:
            return ApiResponse.error(str(e))


class KitchenAnalyticsView(BaseKitchenView):
    def get(self, request):
        """
        Oshxona statistikasi:
        - Tayyorlangan taomlar statistikasi
        - Xarajatlar statistikasi
        - Vaqt oralig'i bo'yicha ma'lumotlar
        
        URL parametrlari:
            - period: week, month, year (default: week)
            - date_from: Boshlanish sanasi (YYYY-MM-DD)
            - date_to: Tugash sanasi (YYYY-MM-DD)
        """
        try:
            period = request.GET.get('period', 'week')
            branch = request.user.employee.branch

            # Vaqt oralig'ini aniqlash
            today = timezone.now().date()

            if period == 'week':
                start_date = today - timedelta(days=7)
                period_name = "So'nggi 7 kun"
            elif period == 'month':
                start_date = today - timedelta(days=30)
                period_name = "So'nggi 30 kun"
            elif period == 'year':
                start_date = today - timedelta(days=365)
                period_name = "So'nggi yil"
            else:
                # Custom date range
                date_from = request.GET.get('date_from', today - timedelta(days=7))
                date_to = request.GET.get('date_to', today)

                if not date_from or not date_to:
                    return ApiResponse.error("Sana oralig'i noto'g'ri kiritilgan")

                try:
                    start_date = datetime.strptime(date_from, '%Y-%m-%d').date()
                    end_date = datetime.strptime(date_to, '%Y-%m-%d').date()
                    period_name = f"{start_date} - {end_date}"
                except ValueError:
                    return ApiResponse.error("Sana formati noto'g'ri (YYYY-MM-DD)")

            # Set end date based on period
            end_date = today if period in ['week', 'month', 'year'] else today

            # Tayyorlangan taomlar statistikasi
            cooked_meals = CookedMeal.objects.filter(
                branch=branch,
                date__date__gte=start_date,
                date__date__lte=end_date,
                is_cooked=True
            ).select_related('recipe')

            # Taomlar bo'yicha guruhlab hisoblash
            meal_stats = {}
            total_servings = 0
            total_cost = Decimal('0')

            for meal in cooked_meals:
                recipe_name = meal.recipe.name
                meal_type = meal.get_meal_type_display()
                key = f"{recipe_name} ({meal_type})"

                if key not in meal_stats:
                    meal_stats[key] = {
                        'count': 0,
                        'total_servings': 0,
                        'total_cost': Decimal('0')
                    }

                meal_stats[key]['count'] += 1
                meal_stats[key]['total_servings'] += meal.servings
                meal_stats[key]['total_cost'] += meal.total_cost

                total_servings += meal.servings
                total_cost += meal.total_cost

            # Kunlik o'rtacha ko'rsatkichlar
            days_count = (end_date - start_date).days + 1
            daily_averages = {
                'avg_servings': round(total_servings / days_count, 2),
                'avg_cost': round(total_cost / days_count, 2)
            }

            # Taom turlari bo'yicha statistika
            meal_types_stats = {}
            for meal in cooked_meals:
                meal_type = meal.get_meal_type_display()
                if meal_type not in meal_types_stats:
                    meal_types_stats[meal_type] = {
                        'count': 0,
                        'total_servings': 0,
                        'total_cost': Decimal('0')
                    }

                meal_types_stats[meal_type]['count'] += 1
                meal_types_stats[meal_type]['total_servings'] += meal.servings
                meal_types_stats[meal_type]['total_cost'] += meal.total_cost

            # Eng ko'p tayyorlangan taomlar
            top_meals = sorted(
                [{'name': k, **v} for k, v in meal_stats.items()],
                key=lambda x: x['total_servings'],
                reverse=True
            )[:5]

            # Mahsulotlar sarfi
            ingredients_usage = {}
            for meal in cooked_meals:
                for ingredient in meal.recipe.recipeingredients.all():
                    product_name = ingredient.product.name
                    quantity = ingredient.quantity * meal.servings

                    if product_name not in ingredients_usage:
                        ingredients_usage[product_name] = {
                            'quantity': 0,
                            'unit': ingredient.product.unit
                        }

                    ingredients_usage[product_name]['quantity'] += quantity

            return ApiResponse.success({
                'period': period_name,
                'summary': {
                    'total_meals': cooked_meals.count(),
                    'total_servings': total_servings,
                    'total_cost': total_cost,
                    'days_count': days_count
                },
                'daily_averages': daily_averages,
                'meal_types': meal_types_stats,
                'top_meals': top_meals,
                'ingredients_usage': ingredients_usage
            })

        except Exception as e:
            return ApiResponse.error(str(e))


class MealPredictionView(BaseKitchenView):
    def get(self, request):
        """
        Keyingi oy uchun taom tayyorlash prognozi
        
        Prognoz qilish usuli:
        1. O'tgan 3 oylik davomat ma'lumotlarini tahlil qilish
        2. Har bir kun turi uchun o'rtacha davomat
        3. Har bir taom turi uchun o'rtacha porsiya
        4. Keyingi oy uchun taxminiy xarajatlar
        """
        try:
            branch = request.user.employee.branch
            today = timezone.now().date()

            # O'tgan 3 oylik ma'lumotlarni olish
            start_date = today - timedelta(days=90)

            # Tayyorlangan taomlar tarixi
            historical_meals = CookedMeal.objects.filter(
                branch=branch,
                date__date__gte=start_date,
                date__date__lte=today,
                is_cooked=True
            ).select_related('recipe')

            # Kunlar bo'yicha guruhlab hisoblash
            daily_stats = {}

            for meal in historical_meals:
                meal_date = meal.date
                weekday = meal_date.strftime('%A')  # Hafta kuni
                meal_type = meal.meal_type

                if weekday not in daily_stats:
                    daily_stats[weekday] = {
                        'breakfast': {'count': 0, 'total_servings': 0},
                        'lunch': {'count': 0, 'total_servings': 0},
                        'dinner': {'count': 0, 'total_servings': 0}
                    }

                daily_stats[weekday][meal_type]['count'] += 1
                daily_stats[weekday][meal_type]['total_servings'] += meal.servings

            # O'rtacha ko'rsatkichlarni hisoblash
            for weekday in daily_stats:
                for meal_type in daily_stats[weekday]:
                    stats = daily_stats[weekday][meal_type]
                    if stats['count'] > 0:
                        stats['avg_servings'] = round(stats['total_servings'] / stats['count'])
                    else:
                        stats['avg_servings'] = 0

                    # O'rtacha xarajatni hisoblash
                    meals_of_type = historical_meals.filter(
                        date__week_day=time.strptime(weekday, '%A').tm_wday + 1,
                        meal_type=meal_type
                    )
                    total_cost = sum(meal.total_cost for meal in meals_of_type)
                    if stats['count'] > 0:
                        stats['avg_cost'] = round(total_cost / stats['count'], 2)
                    else:
                        stats['avg_cost'] = 0

            # Keyingi oy uchun prognoz
            next_month = today + timedelta(days=1)
            end_date = (next_month + timedelta(days=30))

            predictions = []
            current_date = next_month

            while current_date <= end_date:
                weekday = current_date.strftime('%A')
                if weekday in daily_stats:
                    day_prediction = {
                        'date': current_date.strftime('%Y-%m-%d'),
                        'weekday': weekday,
                        'meals': {}
                    }

                    total_day_cost = 0
                    for meal_type, stats in daily_stats[weekday].items():
                        if stats['avg_servings'] > 0:
                            meal_prediction = {
                                'meal_type': meal_type,
                                'predicted_servings': stats['avg_servings'],
                                'predicted_cost': stats['avg_cost']
                            }
                            day_prediction['meals'][meal_type] = meal_prediction
                            total_day_cost += stats['avg_cost']

                    day_prediction['total_day_cost'] = total_day_cost
                    predictions.append(day_prediction)

                current_date += timedelta(days=1)

            # Umumiy prognoz statistikasi
            total_predicted_servings = sum(
                meal['predicted_servings']
                for day in predictions
                for meal in day['meals'].values()
            )

            total_predicted_cost = sum(day['total_day_cost'] for day in predictions)

            summary = {
                'period': f"{next_month.strftime('%Y-%m-%d')} - {end_date.strftime('%Y-%m-%d')}",
                'total_days': len(predictions),
                'total_predicted_servings': total_predicted_servings,
                'total_predicted_cost': total_predicted_cost,
                'daily_average_cost': round(total_predicted_cost / len(predictions), 2)
            }

            return ApiResponse.success({
                'summary': summary,
                'daily_predictions': predictions
            })

        except Exception as e:
            return ApiResponse.error(str(e))
