from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import KitchenRole
from authenticate.utils import PHPJWTAuthentication
from oshxona.api.serializers.serializer import (
    CookedMealSerializer
)
from oshxona.api.utlits.chiqim import generate_outcome_pdf
from oshxona.models import (
    CookedMeal,
    Recipe,
    Stock,
    OutcomeItem,
    PriceTracking
)


class CookedMealView(APIView):
    permission_classes = [Kitche    nRole]
    authentication_classes = [PHPJWTAuthentication]

    def get_recipe_serving_details(self, recipe, branch):
        """
        Retseptning ombordagi mahsulotlarga ko'ra maksimal tayyorlash mumkin bo'lgan porsiya sonini hisoblaydi

        :param recipe: Recipe modeli objekti
        :param branch: Branch modeli objekti
        :return: Maksimal mumkin bo'lgan porsiya soni va ingredient tafsilotlari
        """
        max_possible_servings = float('inf')
        ingredient_details = []

        for ingredient in recipe.recipeingredients.all():
            # Ushbu ingredient uchun ombordan stock olish
            stock = Stock.objects.filter(
                branch=branch,
                product=ingredient.product
            ).first()

            # Agar stock mavjud bo'lmasa, porsiya soni 0 ga teng
            if not stock or stock.quantity == 0:
                return {
                    'max_possible_servings': 0,
                    'ingredients': []
                }

            # Ingredient uchun kerakli miqdorni hisoblash
            possible_servings = int(stock.quantity / ingredient.quantity) if ingredient.quantity > 0 else 0

            # Eng kam porsiya sonini aniqlash
            max_possible_servings = min(max_possible_servings, possible_servings)

            # Ingredient tafsilotlarini saqlash
            ingredient_details.append({
                'product_name': ingredient.product.name,
                'required_per_serving': ingredient.quantity,
                'stock_quantity': stock.quantity,
                'possible_servings': possible_servings,
                'unit': ingredient.product.unit
            })

        return {
            'max_possible_servings': max_possible_servings,
            'ingredients': ingredient_details
        }

    def get(self, request, pk=None):
        """
        Taom ma'lumotlarini olish
        """
        try:
            branch = request.user.employee.branch

            # Bitta taom ma'lumotini olish
            if pk:
                meal = get_object_or_404(CookedMeal, pk=pk, branch=branch)
                serializer = CookedMealSerializer(meal)
                return ApiResponse.success(serializer.data)

            # Barcha taomlarni olish
            meals = CookedMeal.objects.filter(branch=branch).order_by('-cooked_at')
            serializer = CookedMealSerializer(meals, many=True)
            return ApiResponse.success(serializer.data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        """
        Yangi taom qo'shish (tayyorlanmagan holatda)
        """
        try:
            # Tranzaksiya boshlanishi
            with transaction.atomic():
                # So'rov ma'lumotlarini olish
                data = request.data.copy()
                data['branch'] = request.user.employee.branch.id
                data['cooked_by'] = request.user.employee.id

                # Retseptni tekshirish va unga ruxsat borligini tekshirish
                try:
                    recipe = Recipe.objects.get(id=data.get('recipe'))
                    if recipe.branch != request.user.employee.branch:
                        return ApiResponse.error("Sizda ushbu retseptdan foydalanish huquqi yo'q", status=403)
                except Recipe.DoesNotExist:
                    return ApiResponse.error("Retsept topilmadi", status=404)

                # Porsiya sonini tekshirish
                try:
                    servings = Decimal(str(data.get('servings', 0)))
                    if servings <= 0:
                        return ApiResponse.error("Porsiya soni noto'g'ri kiritilgan", status=400)
                except (TypeError, ValueError):
                    return ApiResponse.error("Porsiya soni noto'g'ri formatda", status=400)

                # Retseptning porsiya imkoniyatini tekshirish
                serving_details = self.get_recipe_serving_details(recipe, request.user.employee.branch)
                if servings > serving_details['max_possible_servings']:
                    return ApiResponse.error(
                        f"Retsept faqat {serving_details['max_possible_servings']} porsiyaga yetadi. "
                        f"Siz {servings} porsiya uchun so'rov qildingiz.",
                        status=400
                    )

                # Serializer orqali taomni yaratish
                serializer = CookedMealSerializer(data=data)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Taomni saqlash (tayyorlanmagan holda)
                meal = serializer.save(is_cooked=False)

                return ApiResponse.success(CookedMealSerializer(meal).data, status=201)

        except Exception as e:
            return ApiResponse.error(str(e), status=500)

    def patch(self, request, pk):
        """
        Taom ma'lumotlarini yangilash
        """
        try:
            # Tranzaksiya boshlanishi
            with transaction.atomic():
                # Taomni topish
                try:
                    meal = CookedMeal.objects.get(pk=pk)
                except CookedMeal.DoesNotExist:
                    return ApiResponse.error("Taom topilmadi", status=404)

                # Filial ruxsatini tekshirish
                if meal.branch != request.user.employee.branch:
                    return ApiResponse.error("Sizda ushbu taomni tahrirlash huquqi yo'q", status=403)

                # Tayyorlangan taomni o'zgartirib bo'lmasligi
                if meal.is_cooked:
                    return ApiResponse.error("Tayyorlangan taomni o'zgartirib bo'lmaydi", status=400)

                # Yangilanish ma'lumotlarini olish
                data = request.data.copy()

                # Retseptni o'zgartirishga urinish
                if 'recipe' in data and data['recipe'] != meal.recipe.id:
                    return ApiResponse.error("Retseptni o'zgartirish mumkin emas", status=400)

                # Porsiya sonini tekshirish
                if 'servings' in data:
                    try:
                        servings = Decimal(str(data['servings']))
                        if servings <= 0:
                            return ApiResponse.error("Porsiya soni noto'g'ri kiritilgan", status=400)

                        # Retseptning porsiya imkoniyatini tekshirish
                        serving_details = self.get_recipe_serving_details(meal.recipe, request.user.employee.branch)
                        if servings > serving_details['max_possible_servings']:
                            return ApiResponse.error(
                                f"Retsept faqat {serving_details['max_possible_servings']} porsiyaga yetadi. "
                                f"Siz {servings} porsiya uchun so'rov qildingiz.",
                                status=400
                            )
                    except (TypeError, ValueError):
                        return ApiResponse.error("Porsiya soni noto'g'ri formatda", status=400)

                # Serializer orqali taomni yangilash
                serializer = CookedMealSerializer(meal, data=data, partial=True)
                if not serializer.is_valid():
                    return ApiResponse.error(serializer.errors, status=400)

                # Taomni saqlash
                updated_meal = serializer.save()

                return ApiResponse.success(CookedMealSerializer(updated_meal).data)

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


class ConFirimCooked(APIView):
    permission_classes = [KitchenRole]
    authentication_classes = [PHPJWTAuthentication]

    def post(self, request, pk):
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


from django.http import HttpResponse
from rest_framework.views import APIView

from authenticate.roles import KitchenRole
from authenticate.utils import PHPJWTAuthentication
from oshxona.api.response import ApiResponse
from oshxona.models import Outcome


class OutcomePDFView(APIView):
    """
    Битта чиқим учун PDF экспорт қилиш view
    """
    permission_classes = [KitchenRole]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, pk):
        """
        Белгиланган ID даги чиқим учун PDF яратиш

        URL параметрлари:
        - pk: Чиқим ID си (мажбурий)
        """
        try:
            # Филиални олиш
            branch = request.user.employee.branch

            # Чиқимни топиш ва рухсатни текшириш
            try:
                outcome = Outcome.objects.get(pk=pk, branch=branch)
            except Outcome.DoesNotExist:
                return ApiResponse.error("Чиқим топилмади", status=404)

            # PDF яратиш
            pdf = generate_outcome_pdf(outcome)

            # PDF ни HTTP жавобига ўраш
            response = HttpResponse(pdf, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="outcome_{outcome.id}_export.pdf"'
            return response

        except Exception as e:
            return ApiResponse.error(str(e), status=500)
