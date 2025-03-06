import decimal
import time
from datetime import timedelta, datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum, F, Count, Max, Min, Avg, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.status import HTTP_400_BAD_REQUEST, HTTP_500_INTERNAL_SERVER_ERROR
from rest_framework.views import APIView

from authenticate.roles import KitchenRole
from authenticate.utils import PHPJWTAuthentication
from employer.models.models import Branch, Attendance, Employees
from oshxona.api.response import ApiResponse
from oshxona.api.serializers.serializer import IncomeSerializer, ProductSerializer, IncomeItemSerializer, \
    RecipeSerializer, RecipeIngredientSerializer, \
    IncomeSerializer2, BranchTransferCreateSerializer
from oshxona.api.utlits.pdf import KitchenIncomePDFGenerator
from oshxona.api.validators.validator import IncomeValidator
from oshxona.models import Income, Product, IncomeItem, Stock, BranchTransfer, TransferItem, Recipe, RecipeIngredient, \
    CookedMeal, PriceTracking, OutcomeItem, Outcome
from user.models import Role, User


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
                products = Product.objects.all().order_by('-updated_at')
                serializer = ProductSerializer(products, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        try:
            serializer = ProductSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, status=201)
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


class PdfView(BaseKitchenView):
    def get(self, request, pk):
        try:
            income = get_object_or_404(Income, pk=pk)
            pdf_generator = KitchenIncomePDFGenerator()
            pdf = pdf_generator.generate(income)

            response = HttpResponse(pdf, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="oshxona_kirim_{income.number}.pdf"'
            return response
        except Exception as e:
            return ApiResponse.error(str(e))


class IncomeView(BaseKitchenView):
    def get(self, request, pk=None):
        try:
            if pk:
                income = get_object_or_404(Income, pk=pk)
                serializer = IncomeSerializer2(income)
                return ApiResponse.success(serializer.data)
            else:
                incomes = Income.objects.filter(branch_id=request.branch_id).all().order_by('-updated_at')
                serializer = IncomeSerializer2(incomes, many=True)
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
                errors = validator.validate_income_creation(data)
                if errors:
                    return ApiResponse.error(errors, status=400)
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
                    if errors:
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
                if old_status == new_status:
                    return ApiResponse.error(
                        f'Bir xil statuslarni uzgartirish mumkin emas yani {old_status} dan {new_status} ga utib bulmaydi qanday bu')

                if old_status == 'COMPLETED' and new_status == 'COMPLETED':
                    return ApiResponse.error('Status complateddan complatedga o`tish mumkin emas ', status=400)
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
            # Umumiy ishlatilinadigan fieldlar
            transfer_fields = [
                'id', 'number', 'from_branch_id', 'to_branch_id', 'date', 'status',
                'created_by_id', 'to_employee_id', 'notes', 'created_at', 'updated_at'
            ]

            if pk:
                # Bitta BranchTransfer uchun detail view
                transfer = BranchTransfer.objects.filter(pk=pk).values(*transfer_fields).first()

                if not transfer:
                    return ApiResponse.error("Transfer topilmadi", status=404)

                # Related fieldlarni olish
                transfer['from_branch_name'] = Branch.objects.filter(pk=transfer['from_branch_id']).values_list('name',
                                                                                                                flat=True).first() or ''
                transfer['to_branch_name'] = Branch.objects.filter(pk=transfer['to_branch_id']).values_list('name',
                                                                                                            flat=True).first() or ''
                transfer['created_by_name'] = Employees.objects.filter(pk=transfer['created_by_id']).values_list('name',
                                                                                                                 flat=True).first() or ''
                transfer['to_employee_name'] = Employees.objects.filter(pk=transfer['to_employee_id']).values_list(
                    'name', flat=True).first() or ''

                # Status display qiymatini olish
                status_choices = dict(BranchTransfer.STATUS_CHOICES)
                transfer['status_display'] = status_choices.get(transfer['status'], '')

                # Datetimelarni string formatga o'tkazish
                if transfer['date']:
                    transfer['date'] = transfer['date'].strftime('%Y-%m-%d %H:%M:%S')
                if transfer['created_at']:
                    transfer['created_at'] = transfer['created_at'].strftime('%Y-%m-%d %H:%M:%S')
                if transfer['updated_at']:
                    transfer['updated_at'] = transfer['updated_at'].strftime('%Y-%m-%d %H:%M:%S')

                # Transfer itemlarni olish
                transfer_items = TransferItem.objects.filter(transfer_id=pk).values('id', 'product_id', 'quantity')

                # Productlarni bir marta olish (N+1 muammosini oldini olish)
                product_ids = [item['product_id'] for item in transfer_items]
                products = {p['id']: p['name'] for p in Product.objects.filter(id__in=product_ids).values('id', 'name')}

                # Item ma'lumotlarini to'ldirish
                items_with_names = []
                for item in transfer_items:
                    item_dict = {
                        'id': item['id'],
                        'transfer': pk,
                        'product': item['product_id'],
                        'product_name': products.get(item['product_id'], ''),
                        'quantity': float(item['quantity']) if item['quantity'] else 0
                    }
                    items_with_names.append(item_dict)

                transfer['transferitems'] = items_with_names

                return ApiResponse.success(transfer)

            else:
                # Bir nechta BranchTransfer uchun list view
                transfers_data = BranchTransfer.objects.filter(
                    from_branch_id=request.branch_id
                ).order_by('-updated_at').values(*transfer_fields)

                # Barcha relationlarni bir marta olish
                branch_ids = set()
                employee_ids = set()
                transfer_ids = []

                for transfer in transfers_data:
                    branch_ids.add(transfer['from_branch_id'])
                    branch_ids.add(transfer['to_branch_id'])
                    employee_ids.add(transfer['created_by_id'])
                    employee_ids.add(transfer['to_employee_id'])
                    transfer_ids.append(transfer['id'])

                # Barcha related ma'lumotlarni bir marta olish
                branches = {b['id']: b['name'] for b in Branch.objects.filter(id__in=branch_ids).values('id', 'name')}
                employees = {e['id']: e['name'] for e in
                             Employees.objects.filter(id__in=employee_ids).values('id', 'name')}

                # Status display qiymatlarini olish
                status_choices = dict(BranchTransfer.STATUS_CHOICES)

                # TransferItem larni bir marta olish va guruhlashtirish
                transfer_items = TransferItem.objects.filter(transfer_id__in=transfer_ids).values('id', 'transfer_id',
                                                                                                  'product_id',
                                                                                                  'quantity')

                # Product ma'lumotlarini olish
                product_ids = set(item['product_id'] for item in transfer_items)
                products = {p['id']: p['name'] for p in Product.objects.filter(id__in=product_ids).values('id', 'name')}

                # Transfer itemlarni guruhlashtirish
                transfer_items_grouped = {}
                for item in transfer_items:
                    transfer_id = item['transfer_id']
                    if transfer_id not in transfer_items_grouped:
                        transfer_items_grouped[transfer_id] = []

                    item_dict = {
                        'id': item['id'],
                        'transfer': transfer_id,
                        'product': item['product_id'],
                        'product_name': products.get(item['product_id'], ''),
                        'quantity': float(item['quantity']) if item['quantity'] else 0
                    }
                    transfer_items_grouped[transfer_id].append(item_dict)

                # Natijani tayyorlash
                result = []
                for transfer in transfers_data:
                    transfer_dict = dict(transfer)

                    # Related fieldlar
                    transfer_dict['from_branch_name'] = branches.get(transfer['from_branch_id'], '')
                    transfer_dict['to_branch_name'] = branches.get(transfer['to_branch_id'], '')
                    transfer_dict['created_by_name'] = employees.get(transfer['created_by_id'], '')
                    transfer_dict['to_employee_name'] = employees.get(transfer['to_employee_id'], '')
                    transfer_dict['status_display'] = status_choices.get(transfer['status'], '')

                    # Datetimelarni string formatga o'tkazish
                    if transfer_dict['date']:
                        transfer_dict['date'] = transfer_dict['date'].strftime('%Y-%m-%d %H:%M:%S')
                    if transfer_dict['created_at']:
                        transfer_dict['created_at'] = transfer_dict['created_at'].strftime('%Y-%m-%d %H:%M:%S')
                    if transfer_dict['updated_at']:
                        transfer_dict['updated_at'] = transfer_dict['updated_at'].strftime('%Y-%m-%d %H:%M:%S')

                    # Transfer itemlarni qo'shish
                    transfer_dict['transferitems'] = transfer_items_grouped.get(transfer['id'], [])

                    result.append(transfer_dict)

                return ApiResponse.success(result)

        except Exception as e:
            import traceback
            return ApiResponse.error(f"{str(e)}\n{traceback.format_exc()}")

    def post(self, request):
        try:
            with transaction.atomic():
                # Get data from request
                data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
                items_data = data.pop('items', [])

                # Validate if items exist
                if not items_data:
                    return ApiResponse.error("O'tkazma elementlari kiritilishi shart", status=400)

                # Extract request data
                to_branch_id = data.get('to_branch')
                to_employee_id = data.get('to_employee')
                date_str = data.get('date')
                notes = data.get('notes', '')

                # Validate required fields
                if not to_branch_id:
                    return ApiResponse.error("To'branch ko'rsatilishi shart", status=400)
                if not to_employee_id:
                    return ApiResponse.error("To'employee ko'rsatilishi shart", status=400)
                if not date_str:
                    return ApiResponse.error("Sana ko'rsatilishi shart", status=400)

                # Convert date string to datetime
                try:
                    date = datetime.strptime(date_str, '%Y-%m-%d')
                except ValueError:
                    return ApiResponse.error("Sana formati noto'g'ri (YYYY-MM-DD bo'lishi kerak)", status=400)

                # Create transfer object directly
                transfer = BranchTransfer(
                    from_branch_id=request.branch_id,
                    to_branch_id=to_branch_id,
                    date=date,
                    status='DRAFT',
                    created_by_id=request.user.employee.id,
                    to_employee_id=to_employee_id,
                    notes=notes
                )
                transfer.save()  # This will generate the number using the save method override

                # Process transfer items
                items_to_create = []
                for item in items_data:
                    product_id = item.get('product')
                    quantity = item.get('quantity')

                    if not product_id or not quantity:
                        continue

                    # Convert to integers if they are strings
                    try:
                        product_id = int(product_id)
                        quantity = int(quantity)
                    except (ValueError, TypeError):
                        continue

                    # Check if source branch has enough stock
                    stock = Stock.objects.filter(
                        branch=transfer.from_branch,
                        product_id=product_id
                    ).first()

                    if not stock or stock.quantity < quantity:
                        raise ValueError(
                            f"Mahsulot ID {stock.product.name} uchun yetarli mahsulot mavjud emas. "
                            f"Mavjud: {stock.quantity if stock else 0}, Kerak: {quantity}"
                        )

                    # Create transfer item
                    item = TransferItem(
                        transfer=transfer,
                        product_id=product_id,
                        quantity=quantity
                    )
                    items_to_create.append(item)

                # Bulk create all items
                TransferItem.objects.bulk_create(items_to_create)

                # If auto_complete flag is set, complete the transfer
                auto_complete = data.get('auto_complete', False)
                if auto_complete and (auto_complete is True or auto_complete == 'true' or auto_complete == '1'):
                    transfer.complete()

                # Return the created transfer with its items as a dictionary
                result = {
                    'id': transfer.id,
                    'number': transfer.number,
                    'from_branch': transfer.from_branch_id,
                    'from_branch_name': transfer.from_branch.name,
                    'to_branch': transfer.to_branch_id,
                    'to_branch_name': transfer.to_branch.name,
                    'date': transfer.date.strftime('%Y-%m-%d'),
                    'status': transfer.status,
                    'status_display': transfer.get_status_display(),
                    'created_by': transfer.created_by_id,
                    'created_by_name': transfer.created_by.name,
                    'to_employee': transfer.to_employee_id,
                    'to_employee_name': transfer.to_employee.name,
                    'notes': transfer.notes,
                    'created_at': transfer.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                    'updated_at': transfer.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
                    'transferitems': [
                        {
                            'id': item.id,
                            'product': item.product_id,
                            'product_name': item.product.name,
                            'quantity': item.quantity
                        } for item in transfer.transferitems.all()
                    ]
                }

                return ApiResponse.success(result, status=201)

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
                serializer = BranchTransferCreateSerializer(transfer, data=request.data, partial=True)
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
                print('salomat')
                # Return updated transfer
                response_serializer = BranchTransferCreateSerializer(transfer)
                return ApiResponse.success(response_serializer.data, status=200)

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
        from decimal import Decimal

        def safe_multiply(a, b):
            """
            Безопасное умножение различных числовых типов

            Args:
                a (Decimal/float/int): Первое число
                b (Decimal/float/int): Второе число

            Returns:
                Decimal: Результат умножения
            """
            # Преобразование в Decimal
            a_decimal = Decimal(str(a)) if not isinstance(a, Decimal) else a
            b_decimal = Decimal(str(b)) if not isinstance(b, Decimal) else b

            return a_decimal * b_decimal

        def safe_divide(a, b, default=Decimal('0')):
            """
            Безопасное деление с обработкой ошибок

            Args:
                a (Decimal/float/int): Делимое
                b (Decimal/float/int): Делитель
                default (Decimal, optional): Значение по умолчанию при делении на ноль

            Returns:
                Decimal: Результат деления
            """
            try:
                # Преобразование в Decimal
                a_decimal = Decimal(str(a)) if not isinstance(a, Decimal) else a
                b_decimal = Decimal(str(b)) if not isinstance(b, Decimal) else b

                # Обработка деления на ноль
                return a_decimal / b_decimal if b_decimal != 0 else default
            except (TypeError, ValueError, ZeroDivisionError):
                return default

        def safe_round(value, decimal_places=2):
            """
            Безопасное округление различных числовых типов

            Args:
                value (Decimal/float/int): Число для округления
                decimal_places (int, optional): Количество знаков после запятой

            Returns:
                Decimal: Округленное число
            """
            try:
                # Преобразование в Decimal
                decimal_value = Decimal(str(value)) if not isinstance(value, Decimal) else value
                return decimal_value.quantize(Decimal(f'1.{"0" * decimal_places}'))
            except (TypeError, ValueError):
                return Decimal('0')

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

                    stock_quantity = safe_round(stock.quantity if stock else 0)
                    required_per_serving = safe_round(ingredient.quantity)

                    # Bu mahsulotdan necha porsiya tayyorlash mumkinligi
                    possible_servings = int(
                        safe_divide(stock_quantity, required_per_serving)) if required_per_serving > 0 else 0

                    # Mahsulot narxini olish
                    latest_price = PriceTracking.objects.filter(
                        branch=branch,
                        product=ingredient.product
                    ).order_by('-date').first()

                    current_price = safe_round(latest_price.price if latest_price else 0)

                    # Bir haftalik zahira uchun kerakli miqdor
                    required_for_target = safe_multiply(required_per_serving, target_servings)

                    # Status va tavsiyalar
                    status = "Yetarli"
                    recommendation = ""

                    if stock_quantity == 0:
                        status = "Mavjud emas"
                        recommendation = f"Zudlik bilan {safe_round(required_for_target)} {ingredient.product.unit} sotib olish kerak"
                        missing_ingredients.append({
                            'product_name': ingredient.product.name,
                            'required_quantity': safe_round(required_for_target),
                            'unit': ingredient.product.unit
                        })
                    elif possible_servings < target_servings:
                        status = "Kam qolgan"
                        needed_quantity = safe_round(required_for_target - stock_quantity)
                        recommendation = f"Yana {needed_quantity} {ingredient.product.unit} sotib olish kerak"
                        low_stock_ingredients.append({
                            'product_name': ingredient.product.name,
                            'current_quantity': safe_round(stock_quantity),
                            'needed_quantity': needed_quantity,
                            'unit': ingredient.product.unit
                        })

                    # Eng kam porsiyani aniqlash
                    if possible_servings < max_possible_servings:
                        max_possible_servings = possible_servings

                    ingredients_analysis.append({
                        'product_id': ingredient.product.id,
                        'product_name': ingredient.product.name,
                        'unit': ingredient.product.unit,
                        'required_per_serving': safe_round(required_per_serving),
                        'stock_quantity': safe_round(stock_quantity),
                        'possible_servings': possible_servings,
                        'current_price': safe_round(current_price),
                        'cost_per_serving': safe_round(safe_multiply(required_per_serving, current_price)),
                        'status': status,
                        'recommendation': recommendation,
                        'days_remaining': safe_round(
                            safe_divide(possible_servings, avg_daily_servings), 1
                        ) if avg_daily_servings > 0 else None
                    })

                # Qolgan mahsulotlar necha kunga yetishi
                days_remaining = safe_round(
                    safe_divide(max_possible_servings, avg_daily_servings), 1
                ) if avg_daily_servings > 0 else 0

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
                        'avg_daily_servings': safe_round(avg_daily_servings, 1),
                        'days_remaining': days_remaining,
                        'target_servings': safe_round(target_servings, 1)
                    },
                    'ingredients_analysis': ingredients_analysis,
                    'total_cost_per_serving': safe_round(
                        sum(item['cost_per_serving'] for item in ingredients_analysis)
                    ),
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

                        stock_quantity = safe_round(stock.quantity if stock else 0)
                        required_per_serving = safe_round(ingredient.quantity)

                        possible_servings = int(
                            safe_divide(stock_quantity, required_per_serving)
                        ) if required_per_serving > 0 else 0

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
                            total_cost += safe_multiply(ingredient.quantity, latest_price.price)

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
                        'target_servings': safe_round(target_servings, 1),
                        'cost_per_serving': safe_round(total_cost, 2),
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
    def get(self, request):
        """
        Ombor ma'lumotlarini olish - barcha action ma'lumotlarini bir so'rovda qaytaradi
        """
        try:
            branch = request.user.employee.branch

            # Barcha stocklar
            stocks = Stock.objects.filter(branch=branch).select_related('product')
            all_stocks = []

            # Kam qolgan mahsulotlar
            low_stocks = []

            for stock in stocks:
                # Asosiy stock ma'lumotlari
                stock_data = {
                    'id': stock.id,
                    'product_id': stock.product.id,
                    'product_name': stock.product.name,
                    'unit': stock.product.unit,
                    'quantity': stock.quantity
                }
                all_stocks.append(stock_data)

                # Kam qolgan mahsulotlar
                if stock.quantity <= stock.product.min_quantity:
                    low_stocks.append(stock_data)

                # Details action ma'lumotlarini qo'shamiz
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

                stock_data['details'] = {
                    'current_quantity': stock.quantity,
                    'current_price': latest_price.price if latest_price else 0,
                    'total_income': total_income,
                    'total_outcome': total_outcome
                }

                # Movements action ma'lumotlarini qo'shamiz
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
                stock_data['movements'] = movements

            # Analytics action ma'lumotlarini qo'shamiz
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

            analytics = {
                'top_used_products': list(top_used),
                'price_changed_products': list(price_changes)
            }

            # Barcha ma'lumotlarni bir joyga to'plab qaytarish
            return ApiResponse.success({
                'all_stocks': all_stocks,
                'low_stocks': low_stocks,
                'analytics': analytics
            })

        except Exception as e:
            return ApiResponse.error(str(e))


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
                    'product_id': price.product.id,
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

                # Trendni yig'ish uchun
                price_trend = []

                result = []
                for price in prices:
                    # Oldingi narxni topish
                    previous_price = PriceTracking.objects.filter(
                        branch=branch,
                        product=price.product,
                        date__lt=price.date
                    ).order_by('-date').first()

                    old_price = previous_price.price if previous_price else price.price
                    change_percentage = (
                        ((price.price - old_price) / old_price * 100)
                        if old_price and old_price != 0 else 0
                    )

                    result.append({
                        'id': price.id,
                        'product_id': price.product.id,
                        'product_name': price.product.name,
                        'price': price.price,
                        'old_price': old_price,
                        'change_percentage': round(change_percentage, 2),
                        'date': price.date,
                        'recorded_by': price.recorded_by.name if price.recorded_by else None,
                    })

                    # Trend ma'lumotlarini yig'ish
                    price_trend.append({
                        'date': price.date,
                        'price': price.price,
                        'change_percentage': round(change_percentage, 2),
                    })

                response_data = result

                # Agar bitta mahsulot bo'lsa, trend qo'shamiz
                if product_id and len(result) > 0:
                    response_data.append({
                        'trend': price_trend
                    })

                return ApiResponse.success(response_data)

            # Narx statistikasi
            elif action == 'analytics':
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
                            'product_id': product.id,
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
            period = request.GET.get('period')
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
                date__gte=start_date,
                date__lte=end_date,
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
                date__gte=start_date,
                date__lte=today,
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
                        'breakfast': {'count': 0, 'total_servings': 0, 'avg_cost': 0},
                        'lanch': {'count': 0, 'total_servings': 0, 'avg_cost': 0},
                        'dinner': {'count': 0, 'total_servings': 0, 'avg_cost': 0}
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

                    # Make sure we initialize with a Decimal value
                    total_day_cost = decimal.Decimal('0.0')

                    for meal_type, stats in daily_stats[weekday].items():
                        if stats['avg_servings'] > 0:
                            # Convert to Decimal to avoid type mismatch
                            predicted_cost = decimal.Decimal(str(stats['avg_cost']))

                            meal_prediction = {
                                'meal_type': meal_type,
                                'predicted_servings': stats['avg_servings'],
                                'predicted_cost': predicted_cost
                            }
                            day_prediction['meals'][meal_type] = meal_prediction

                            # Add to total_day_cost (both Decimal now)
                            total_day_cost += predicted_cost

                    day_prediction['total_day_cost'] = total_day_cost
                    predictions.append(day_prediction)

                current_date += timedelta(days=1)

            # Umumiy prognoz statistikasi
            total_predicted_servings = sum(
                meal['predicted_servings']
                for day in predictions
                for meal in day['meals'].values()
            )

            # Make sure to use Decimal for consistent calculations
            total_predicted_cost = sum(day['total_day_cost'] for day in predictions)

            summary = {
                'period': f"{next_month.strftime('%Y-%m-%d')} - {end_date.strftime('%Y-%m-%d')}",
                'total_days': len(predictions),
                'total_predicted_servings': total_predicted_servings,
                'total_predicted_cost': float(total_predicted_cost),  # Convert to float for JSON serialization
                'daily_average_cost': float(round(total_predicted_cost / len(predictions), 2)) if predictions else 0
            }

            return ApiResponse.success({
                'summary': summary,
                'daily_predictions': predictions
            })

        except Exception as e:
            return ApiResponse.error(str(e))


class OutcomeView(BaseKitchenView):
    def get(self, request, pk=None):
        """
        Chiqimlar ma'lumotlarini olish
        """
        try:
            branch = request.user.employee.branch

            # Bitta chiqimni olish
            if pk:
                try:
                    outcome = Outcome.objects.get(pk=pk, branch=branch)
                except Outcome.DoesNotExist:
                    return ApiResponse.error("Chiqim topilmadi", status=404)

                # Chiqim ma'lumotlarini tayyorlash
                outcome_data = {
                    'id': outcome.id,
                    'branch': outcome.branch.name,
                    'date': outcome.date,
                    'description': outcome.description,
                    'status': outcome.status,
                    'status_display': outcome.get_status_display(),
                    'created_by': outcome.created_by.name if outcome.created_by else None,
                    'created_at': outcome.created_at,
                    'items': []
                }

                # Elementlarni va ularning narxlarini olish
                total_cost = Decimal('0')
                total_quantity = Decimal('0')
                unique_products = set()

                for item in outcome.items.select_related('product').all():
                    price = item.get_last_price()
                    item_cost = price * item.quantity
                    total_cost += item_cost
                    total_quantity += item.quantity
                    unique_products.add(item.product)

                    # Mahsulot rasmi uchun qo'shimcha logic
                    product_image = None
                    try:
                        if item.product.img and hasattr(item.product.img, 'url'):
                            product_image = item.product.img.url
                    except (ValueError, AttributeError):
                        product_image = None

                    outcome_data['items'].append({
                        'id': item.id,
                        'product_name': item.product.name,
                        'product_id': item.product.id,
                        'quantity': item.quantity,
                        'unit': item.product.unit,
                        'price': price,
                        'total_cost': item_cost,
                        'notes': item.notes,
                        'product_image': product_image
                    })

                # Qo'shimcha statistika
                outcome_data.update({
                    'total_cost': total_cost,
                    'total_quantity': total_quantity,
                    'unique_products_count': len(unique_products),
                    'average_item_cost': total_cost / len(outcome_data['items']) if outcome_data['items'] else 0
                })

                return ApiResponse.success(outcome_data)

            else:
                # Barcha chiqimlarni olish
                outcomes = Outcome.objects.filter(branch=branch).order_by('-date')
                outcomes_list = []
                total_outcomes_cost = Decimal('0')

                for outcome in outcomes:
                    # Umumiy xarajatni hisoblash
                    outcome_total_cost = Decimal('0')
                    items_count = outcome.items.count()
                    unique_products = set()
                    total_quantity = Decimal('0')

                    # Itemslar ro'yxatini tayyorlash
                    items_list = []

                    for item in outcome.items.select_related('product').all():
                        price = item.get_last_price()
                        item_total_cost = price * item.quantity
                        outcome_total_cost += item_total_cost
                        total_quantity += item.quantity
                        unique_products.add(item.product)

                        # Mahsulot rasmi
                        product_image = None
                        try:
                            if item.product.img and hasattr(item.product.img, 'url'):
                                product_image = item.product.img.url
                        except (ValueError, AttributeError):
                            product_image = None

                        items_list.append({
                            'product_name': item.product.name,
                            'product_id': item.product.id,
                            'quantity': item.quantity,
                            'unit': item.product.unit,
                            'price': price,
                            'total_cost': item_total_cost,
                            'product_image': product_image
                        })

                    total_outcomes_cost += outcome_total_cost

                    outcomes_list.append({
                        'id': outcome.id,
                        'date': outcome.date,
                        'description': outcome.description,
                        'status': outcome.status,
                        'status_display': outcome.get_status_display(),
                        'created_by': outcome.created_by.name if outcome.created_by else None,
                        'items_count': items_count,
                        'items_list': items_list,  # Itemslar ro'yxati rasmlari bilan
                        'total_cost': outcome_total_cost,
                        'total_quantity': total_quantity,
                        'unique_products_count': len(unique_products)
                    })

                # Jami statistika
                return ApiResponse.success({
                    'outcomes': outcomes_list,
                    'total_outcomes_count': len(outcomes_list),
                    'total_outcomes_cost': total_outcomes_cost
                })

        except Exception as e:
            return ApiResponse.error(str(e))


class BrnachesVew(BaseKitchenView):
    def get(self, request):
        try:
            branch_id = request.branch_id
            branches = Branch.objects.filter(~Q(id=branch_id)).all()
            data_list = []
            for branch in branches:
                data_list.append({
                    'id': branch.id,
                    'name': branch.name,
                })
            return ApiResponse.success(data_list)
        except Exception as e:
            return ApiResponse.error(str(e))


class AttandanceForCooker(BaseKitchenView):
    def get(self, request):
        """Davomat ma'lumotlarini olish"""
        try:
            # Filterlar - default qiymatlar bilan
            branch_id = request.branch_id

            # Date ni olish - string formatda bo'lishi kerak
            today_string = datetime.today().strftime('%Y-%m-%d')
            date_param = request.GET.get('date', today_string)
            print(date_param)

            # String formatdagi sana bilan ishlash
            search_date = datetime.strptime(date_param, '%Y-%m-%d').date()

            if not branch_id:
                return ApiResponse.error(
                    {"detail": "Branch ID topilmadi"},
                    status=HTTP_400_BAD_REQUEST
                )

            # Asosiy queryset
            try:
                queryset = Attendance.objects.filter(
                    employee__branch_id=branch_id
                ).filter(~Q(status='ABSENT'), date=search_date).select_related(
                    'employee',
                    'employee__user',
                    'employee__department'
                )
            except Exception as query_error:
                return ApiResponse.error(
                    {"detail": f"Ma'lumotlarni olishda xatolik: {str(query_error)}"},
                    status=HTTP_500_INTERNAL_SERVER_ERROR
                )

            # Serializatsiya

            response_data = {
                'attendances': queryset.count(),
            }

            return ApiResponse.success(response_data)

        except Exception as e:
            return ApiResponse.error(
                {'detail': f"Tizim xatosi: {str(e)}"},
                status=HTTP_500_INTERNAL_SERVER_ERROR
            )


class EmployerSupplierView(BaseKitchenView):
    def get(self, request):
        try:
            role = Role.objects.filter(name='supplier').first()
            users = User.objects.filter(role=role).all()
            employers = Employees.objects.filter(user__in=users).filter(Q(branch_id=request.branch_id)).all()
            employer_list = []
            for employer in employers:
                employer_list.append({
                    'id': employer.id,
                    'name': employer.name,

                })
            return ApiResponse.success(employer_list)
        except Exception as e:
            return ApiResponse.error(str(e))
