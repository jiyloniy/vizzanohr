from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Count, Q
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.salary import IncomeSerializer, IncomeDetailSerializer, EmployeeLoanSerializer
from employer.api.serializer.tranpotchiqim import ExpenseSerializer, ExpenseDetailSerializer
from employer.models.mdoels2 import OrderModels
from employer.models.salary import Income, Expense, AvailableFunds, EmployeeTransportAllowance, EmployeeLoan


class IncomeCRUDView(APIView):
    """Income CRUD operations for financial management"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, pk=None):
        """
        Get income data with detailed information about expenses.
        For single income, includes all expense details with recipient information and categorization.
        """
        try:
            branch_id = request.branch_id

            if pk:
                # Get single income with all details
                income = get_object_or_404(Income, pk=pk, branch_id=branch_id)

                # Get basic income data
                income_data = IncomeDetailSerializer(income).data

                return ApiResponse.success(income_data)
            else:
                # Get all incomes with filters
                incomes = Income.objects.filter(branch_id=branch_id)

                # Apply filters
                income_type = request.query_params.get('income_type')
                if income_type:
                    incomes = incomes.filter(income_type=income_type)

                currency = request.query_params.get('currency')
                if currency:
                    incomes = incomes.filter(currency=currency)

                start_date = request.query_params.get('start_date')
                end_date = request.query_params.get('end_date')
                if start_date and end_date:
                    incomes = incomes.filter(income_date__range=[start_date, end_date])
                elif start_date:
                    incomes = incomes.filter(income_date__gte=start_date)
                elif end_date:
                    incomes = incomes.filter(income_date__lte=end_date)

                is_fully_spent = request.query_params.get('is_fully_spent')
                if is_fully_spent is not None:
                    incomes = incomes.filter(is_fully_spent=is_fully_spent == 'true')

                has_expenses = request.query_params.get('has_expenses')
                if has_expenses is not None:
                    incomes_with_expenses = Expense.objects.values('income_source').distinct()
                    if has_expenses == 'true':
                        incomes = incomes.filter(id__in=incomes_with_expenses)
                    else:
                        incomes = incomes.exclude(id__in=incomes_with_expenses)

                # Get ordering
                order_by = request.query_params.get('order_by', '-income_date')
                incomes = incomes.order_by(order_by)

                # Get count before slicing
                total_count = incomes.count()

                # Serialize with additional data
                income_list = []

                for income in incomes:
                    # Basic income data
                    income_data = IncomeSerializer(income).data

                    # Get expense statistics
                    expenses = Expense.objects.filter(income_source=income)
                    expense_count = expenses.count()
                    total_expenses = expenses.aggregate(total=Sum('uzs_equivalent'))['total'] or 0

                    # Add expense summary
                    income_data['expense_summary'] = {
                        'expense_count': expense_count,
                        'total_spent': total_expenses,
                        'spending_percentage': (
                                total_expenses / income.uzs_equivalent * 100) if income.uzs_equivalent else 0
                    }

                    # Count expenses by type
                    type_counts = {}
                    for exp_type, _ in Expense.EXPENSE_TYPES:
                        type_counts[exp_type] = expenses.filter(expense_type=exp_type).count()
                    income_data['expense_type_counts'] = type_counts

                    # Check if has salary payments
                    has_salary = expenses.filter(expense_type__in=['SALARY', 'BONUS']).exists()
                    has_advance = expenses.filter(expense_type='ADVANCE').exists()
                    has_transfer = expenses.filter(expense_type='TRANSFER').exists()

                    income_data['has_salary_payments'] = has_salary
                    income_data['has_advances'] = has_advance
                    income_data['has_transfers'] = has_transfer
                    income_data['can_be_modified'] = expense_count == 0

                    income_list.append(income_data)

                # Calculate summary statistics
                total_amount_uzs = Income.objects.filter(
                    branch_id=branch_id,
                    currency='UZS'
                ).aggregate(total=Sum('amount'))['total'] or 0

                total_amount_usd = Income.objects.filter(
                    branch_id=branch_id,
                    currency='USD'
                ).aggregate(total=Sum('amount'))['total'] or 0

                # Remaining amounts separated by currency
                remaining_uzs = Income.objects.filter(
                    branch_id=branch_id,
                    currency='UZS'
                ).aggregate(total=Sum('remaining_amount'))['total'] or 0

                remaining_usd = Income.objects.filter(
                    branch_id=branch_id,
                    currency='USD'
                ).aggregate(total=Sum('remaining_amount'))['total'] or 0

                total_expenses = Expense.objects.filter(
                    income_source__branch_id=branch_id
                ).aggregate(total=Sum('uzs_equivalent'))['total'] or 0

                # Group expenses by type for summary
                expense_by_type = {}
                for exp_type, _ in Expense.EXPENSE_TYPES:
                    exp_sum = Expense.objects.filter(
                        income_source__branch_id=branch_id,
                        expense_type=exp_type
                    ).aggregate(total=Sum('uzs_equivalent'))['total'] or 0

                    expense_by_type[exp_type] = {
                        'total': exp_sum,
                        'percentage': (exp_sum / total_expenses * 100) if total_expenses else 0
                    }

                response_data = {
                    'incomes': income_list,
                    'total_count': total_count,
                    'summary': {
                        'total_amount_uzs': total_amount_uzs,
                        'total_amount_usd': total_amount_usd,
                        'total_expenses': total_expenses,
                        'remaining_funds': {
                            'uzs': remaining_uzs,
                            'usd': remaining_usd
                        },
                        'expense_by_type': expense_by_type
                    }
                }

                return ApiResponse.success(response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def post(self, request):
        """Create a new income entry"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id

            # If currency is USD, ensure exchange_rate is provided
            if data.get('currency') == 'USD' and not data.get('exchange_rate'):
                return ApiResponse.error("USD kirimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent if needed
            if data.get('currency') == 'USD':
                amount = Decimal(str(data.get('amount', 0)))
                exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                data['uzs_equivalent'] = amount * exchange_rate
            elif data.get('currency') == 'UZS':
                # For UZS, the UZS equivalent is just the amount
                data['uzs_equivalent'] = data.get('amount')

            # Set remaining_amount to be equal to the original amount
            # This way, UZS incomes have UZS remaining and USD incomes have USD remaining
            if data.get('amount'):
                data['remaining_amount'] = data.get('amount')

            # Set income date to now if not provided
            if not data.get('income_date'):
                data['income_date'] = timezone.now().date()

            serializer = IncomeSerializer(data=data)
            if serializer.is_valid():
                income = serializer.save()

                # Update available funds
                self._update_available_funds(request.branch_id)

                return ApiResponse.success(IncomeDetailSerializer(income).data, status=status.HTTP_201_CREATED)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def put(self, request, pk):
        """Update an income entry (only if no expenses are linked)"""
        try:
            branch_id = request.branch_id
            income = get_object_or_404(Income, pk=pk, branch_id=branch_id)

            # Check if income has linked expenses
            if Expense.objects.filter(income_source=income).exists():
                return ApiResponse.error(
                    "Bu kirim allaqachon ishlatilgan va o'zgartirib bo'lmaydi. Avval bog'liq chiqimlarni o'chiring.",
                    status=status.HTTP_400_BAD_REQUEST
                )

            data = request.data.copy()
            data['branch'] = branch_id
            data['updated_by'] = request.user.employee.id

            # If currency is USD, ensure exchange_rate is provided
            if data.get('currency') == 'USD' and not data.get('exchange_rate'):
                return ApiResponse.error("USD kirimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent if needed
            if data.get('currency') == 'USD':
                amount = Decimal(str(data.get('amount', 0)))
                exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                data['uzs_equivalent'] = amount * exchange_rate
            elif data.get('currency') == 'UZS':
                data['uzs_equivalent'] = data.get('amount')

            # Set remaining_amount to be equal to the original amount
            # Since there are no expenses yet
            if data.get('amount'):
                data['remaining_amount'] = data.get('amount')

            serializer = IncomeSerializer(income, data=data)
            if serializer.is_valid():
                serializer.save()

                # Update available funds
                self._update_available_funds(branch_id)

                return ApiResponse.success(serializer.data)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Partially update an income entry (only allowed fields if expenses exist)"""
        try:
            branch_id = request.branch_id
            income = get_object_or_404(Income, pk=pk, branch_id=branch_id)

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id
            print(data)
            # Check if income has linked expenses
            has_expenses = Expense.objects.filter(income_source=income).exists()

            if has_expenses:
                # print(1)
                # # If has expenses, only allow updates to certain fields
                # allowed_fields = ['description', 'reference_number']

                # Filter out non-allowed fields
                # for field in list(data.keys()):
                #     if field not in allowed_fields and field != 'updated_by':
                #         data.pop(field)

                # if not data:
                    return ApiResponse.error(
                        "Bu kirim allaqachon ishlatilgan. Faqat izoh va hujjat raqamini o'zgartirish mumkin.",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                print(2)
                # If no expenses, can update all fields
                data['branch'] = branch_id

                # If updating currency to USD, ensure exchange_rate is provided
                if data.get('currency') == 'USD' and not data.get('exchange_rate') and not income.exchange_rate:
                    return ApiResponse.error("USD kirimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                # Calculate UZS equivalent if currency or amount changing
                if 'currency' in data or 'amount' in data or 'exchange_rate' in data:
                    currency = data.get('currency', income.currency)

                    if currency == 'USD':
                        amount = Decimal(str(data.get('amount', income.amount)))
                        exchange_rate = Decimal(str(data.get('exchange_rate', income.exchange_rate or 0)))

                        if exchange_rate == 0:
                            return ApiResponse.error("USD kirimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                                                     status=status.HTTP_400_BAD_REQUEST)

                        data['uzs_equivalent'] = amount * exchange_rate
                    elif currency == 'UZS':
                        data['uzs_equivalent'] = Decimal(str(data.get('amount', income.amount)))

                # Set remaining_amount to be equal to new amount if amount is changing
                # Since no expenses, remaining = amount
                if 'amount' in data:
                    data['remaining_amount'] = data['amount']
            print(4)
            print(data)
            serializer = IncomeSerializer(income, data=data, partial=True)
            print(5)
            if serializer.is_valid():
                print(6)
                updated_income = serializer.save()
                print(7)
                # Update available funds if amount-related fields were updated
                if any(field in data for field in ['amount', 'currency', 'exchange_rate', 'uzs_equivalent']):
                    self._update_available_funds(branch_id)
                print(8)
                return ApiResponse.success(IncomeDetailSerializer(updated_income).data)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an income entry (only if no expenses are linked)"""
        try:
            branch_id = request.branch_id
            income = get_object_or_404(Income, pk=pk, branch_id=branch_id)

            # Check if income has linked expenses
            if Expense.objects.filter(income_source=income).exists():
                return ApiResponse.error(
                    "Bu kirim allaqachon ishlatilgan va o'chirib bo'lmaydi. Avval bog'liq chiqimlarni o'chiring.",
                    status=status.HTTP_400_BAD_REQUEST
                )

            income.delete()

            # Update available funds
            self._update_available_funds(branch_id)

            return ApiResponse.success({"message": "Kirim muvaffaqiyatli o'chirildi"})
        except Exception as e:
            return ApiResponse.error(str(e))

    def _update_available_funds(self, branch_id):
        """Helper method to update available funds for the branch"""
        try:
            available_funds, created = AvailableFunds.objects.get_or_create(branch_id=branch_id)
            available_funds.update_funds()
        except Exception as e:
            # Log error but don't raise it to prevent transaction failure
            print(f"Error updating available funds: {str(e)}")


class AvailableFundsView(APIView):
    """Income CRUD operations for financial management"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        try:
            branh_id = request.branch_id
            all_income_count = Income.objects.filter(branch_id=branh_id).count()
            all_income_count_usd = Income.objects.filter(branch_id=branh_id, currency='USD').count()
            all_income_count_uzs = Income.objects.filter(branch_id=branh_id, currency='UZS').count()
            all_expence_count = Expense.objects.filter(branch_id=branh_id).count()
            all_expence_count_usd = Expense.objects.filter(branch_id=branh_id, currency='USD').count()
            all_expence_count_uzs = Expense.objects.filter(branch_id=branh_id, currency='UZS').count()
            funds = AvailableFunds.objects.get(branch_id=branh_id)
            data = {
                "total_income_uzs": funds.total_income_uzs,
                "total_income_usd": funds.total_income_usd,
                "remaining_uzs": funds.remaining_uzs,
                "remaining_usd": funds.remaining_usd,
                "last_updated": funds.last_updated,
                "all_income_count": all_income_count,
                "all_expence_count": all_expence_count,
                "all_income_count_usd": all_income_count_usd,
                "all_income_count_uzs": all_income_count_uzs,
                "all_expence_count_usd": all_expence_count_usd,
                "all_expence_count_uzs": all_expence_count_uzs,
            }
            return ApiResponse.success(data)
        except AvailableFunds.DoesNotExist:
            return ApiResponse.error(
                message='Dasturchiga murjat qiling iltimos!'
            )
        except Exception as e:
            return ApiResponse.error(str(e))


class TransportExpenseView(APIView):
    """Transport expense operations for external transport providers"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a general transport expense for external providers"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'TRANSPORT'  # Force expense type to TRANSPORT

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("To'lov miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Create expense data
            expense_data = {
                'expense_type': 'TRANSPORT',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient_employee': data.get('recipient_employee'),
                'recipient': data.get('recipient'),
                'expense_date': data.get('expense_date', timezone.now().date()),
                'description': data.get('description', f"Transport to'lovi: {data.get('recipient')}"),
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            # Add order model if provided
            if data.get('order_model'):
                expense_data['order_model'] = data.get('order_model')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                return ApiResponse.success({
                    'expense': expense_serializer.data,
                    'message': 'Transport to\'lovi muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Partially update a transport expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='TRANSPORT')

            # Check if this expense is linked to an EmployeeTransportAllowance
            has_transport_allowance = EmployeeTransportAllowance.objects.filter(expense=expense).exists()
            if has_transport_allowance:
                return ApiResponse.error(
                    "Bu transport to'lovi xodim transport to'loviga bog'langan va o'zgartirib bo'lmaydi.",
                    status=status.HTTP_400_BAD_REQUEST
                )

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'TRANSPORT':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("To'lov miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                return ApiResponse.success({
                    'expense': ExpenseDetailSerializer(updated_expense).data,
                    'message': 'Transport to\'lovi muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a transport expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='TRANSPORT')

            # Check if this expense is linked to an EmployeeTransportAllowance
            transport_allowances = EmployeeTransportAllowance.objects.filter(expense=expense)
            if transport_allowances.exists():
                return ApiResponse.error(
                    "Bu transport to'lovi xodim transport to'loviga bog'langan va o'chirib bo'lmaydi. "
                    "Avval bog'langan xodim transport to'lovlarini o'chiring.",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Transport to\'lovi muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class UtilityPaymentView(APIView):
    """Utility payment operations (kommunal to'lovlar)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a utility payment using expense_date for month tracking"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'UTILITIES'  # Force expense type to UTILITIES

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("To'lov miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the description
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'UTILITIES',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description') or f"Kommunal to'lov - {month_name} {payment_year}",
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Kommunal to\'lov muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a utility payment"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='UTILITIES')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'UTILITIES':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("To'lov miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update description if expense_date changes
            if 'expense_date' in data:
                try:
                    expense_date = data.get('expense_date')
                    date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                    payment_month = date_obj.month
                    payment_year = date_obj.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    # Update description with new date information if it matches the pattern
                    if expense.description and 'Kommunal to\'lov - ' in expense.description:
                        data['description'] = f"Kommunal to'lov - {month_name} {payment_year}"
                except (ValueError, TypeError):
                    return ApiResponse.error(
                        "To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Kommunal to\'lov muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a utility payment"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='UTILITIES')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Kommunal to\'lov muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class FoodExpenseView(APIView):
    """Food expense operations (oziq-ovqat xarajatlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a food expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'FOOD'  # Force expense type to FOOD

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the description
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'FOOD',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description') or f"Oziq-ovqat xarajati - {month_name} {payment_year}",
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Oziq-ovqat xarajati muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a food expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='FOOD')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'FOOD':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update description if expense_date changes
            if 'expense_date' in data:
                try:
                    expense_date = data.get('expense_date')
                    date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                    payment_month = date_obj.month
                    payment_year = date_obj.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    # Update description with new date information if it matches the pattern
                    if expense.description and 'Oziq-ovqat xarajati - ' in expense.description:
                        data['description'] = f"Oziq-ovqat xarajati - {month_name} {payment_year}"
                except (ValueError, TypeError):
                    return ApiResponse.error(
                        "To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Oziq-ovqat xarajati muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a food expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='FOOD')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Oziq-ovqat xarajati muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class OfficeExpenseView(APIView):
    """Office expense operations (ofis harajatlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create an office expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'OFFICE'  # Force expense type to OFFICE

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate description is not empty (required for office expenses)
            if not data.get('description') or len(data.get('description').strip()) == 0:
                return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'OFFICE',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required for office expenses
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Ofis harajati muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update an office expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='OFFICE')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'OFFICE':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data:
                if not data.get('description') or len(data.get('description').strip()) == 0:
                    return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Ofis harajati muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an office expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='OFFICE')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Ofis harajati muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class HygieneExpenseView(APIView):
    """Hygiene expense operations (sanitar-gigiyenik vositalar uchun harajatlar)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a hygiene expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'HYGIENE'  # Force expense type to HYGIENE

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            amount = Decimal(str(data.get('amount', 0)))
            # Valyutani income manbasidan olish
            income_currency = income_source.currency
            request_currency = data.get('currency', income_currency)

            # Valyuta bo'yicha UZS ekvivalentini hisoblash
            if request_currency == 'USD':
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                uzs_equivalent = amount * exchange_rate

                # Income source'dagi mavjud USD mablag'larni tekshirish
                total_usd_expenses = Expense.objects.filter(
                    income_source=income_source,
                    currency='USD'
                ).aggregate(total=Sum('amount'))['total'] or 0

                available_usd = income_source.amount - total_usd_expenses

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # UZS chiqimi uchun to'g'ridan-to'g'ri amount ishlatiladi
                uzs_equivalent = amount

                # UZS kirim uchun UZS xarajatlarni tekshirish
                total_uzs_expenses = Expense.objects.filter(
                    income_source=income_source,
                    currency='UZS'
                ).aggregate(total=Sum('amount'))['total'] or 0

                available_uzs = income_source.amount - total_uzs_expenses

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense
            expense_data = {
                'expense_type': 'HYGIENE',
                'amount': amount,
                'currency': request_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee', None),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if request_currency == 'USD':
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Sanitar-gigiyenik vositalar uchun harajat muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a hygiene expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='HYGIENE')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'HYGIENE':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data and not data.get('description'):
                return ApiResponse.error(
                    "Tavsif maydoni to'ldirilishi shart",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Eski qiymatlarni saqlash
            old_amount = expense.amount
            old_uzs_equivalent = expense.uzs_equivalent
            new_amount = Decimal(str(data.get('amount', old_amount)))
            new_uzs_equivalent = old_uzs_equivalent

            # Agar amount yoki exchange_rate o'zgargan bo'lsa, yangi qiymatlarni hisoblash
            if 'amount' in data or 'exchange_rate' in data:
                # Valyutani tekshirish
                currency = expense.currency

                if currency == 'USD':
                    # USD chiqim uchun exchange_rate kerak
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    new_uzs_equivalent = new_amount * exchange_rate
                    data['uzs_equivalent'] = new_uzs_equivalent
                    data['exchange_rate'] = exchange_rate

                    # Yetarli USD bor-yo'qligini tekshirish
                    amount_difference = new_amount - old_amount

                    if amount_difference > 0:
                        # Kirim manbasidagi mavjud USD mablag'larni tekshirish (joriy chiqimni hisobga olmaganda)
                        total_usd_expenses = Expense.objects.filter(
                            income_source=expense.income_source,
                            currency='USD'
                        ).exclude(id=expense.id).aggregate(total=Sum('amount'))['total'] or 0

                        available_usd = expense.income_source.amount - total_usd_expenses

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # UZS chiqimi uchun to'g'ridan-to'g'ri amount ishlatiladi
                    new_uzs_equivalent = new_amount
                    data['uzs_equivalent'] = new_uzs_equivalent

                    # UZS qoldig'ini tekshirish
                    amount_difference = new_amount - old_amount

                    if amount_difference > 0:
                        # Kirim manbasidagi mavjud UZS mablag'larni tekshirish (joriy chiqimni hisobga olmaganda)
                        total_uzs_expenses = Expense.objects.filter(
                            income_source=expense.income_source,
                            currency='UZS'
                        ).exclude(id=expense.id).aggregate(total=Sum('amount'))['total'] or 0

                        available_uzs = expense.income_source.amount - total_uzs_expenses

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Income source o'zgartirish bilan bog'liq tekshirishlar
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                old_income_source = expense.income_source
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Yangi income source'da yetarli mablag' bor-yo'qligini tekshirish
                if expense.currency == 'USD':
                    # USD chiqimi uchun
                    total_usd_expenses = Expense.objects.filter(
                        income_source=new_income_source,
                        currency='USD'
                    ).aggregate(total=Sum('amount'))['total'] or 0

                    available_usd = new_income_source.amount - total_usd_expenses

                    if available_usd < new_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    # UZS chiqimi uchun
                    total_uzs_expenses = Expense.objects.filter(
                        income_source=new_income_source,
                        currency='UZS'
                    ).aggregate(total=Sum('amount'))['total'] or 0

                    available_uzs = new_income_source.amount - total_uzs_expenses

                    if available_uzs < new_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Amount, income source o'zgargan bo'lsa, qoldiqlarni yangilash
                if 'amount' in data or 'exchange_rate' in data or 'income_source' in data:
                    if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                        # Eski va yangi income source'larni yangilash
                        old_income_source.update_remaining_amount()
                        new_income_source.update_remaining_amount()
                    else:
                        # Faqat joriy income source'ni yangilash
                        updated_expense.income_source.update_remaining_amount()

                # Extract payment month information
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Sanitar-gigiyenik vositalar uchun harajat muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a hygiene expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='HYGIENE')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Income source qoldig'ini yangilash
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Sanitar-gigiyenik vositalar uchun harajat muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))


class ITExpenseView(APIView):
    """IT expense operations (IT va internet harajatlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create an IT expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'IT'  # Force expense type to IT

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate description is not empty (required for IT expenses)
            if not data.get('description') or len(data.get('description').strip()) == 0:
                return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'IT',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required for IT expenses
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'IT va internet harajati muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update an IT expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='IT')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'IT':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data:
                if not data.get('description') or len(data.get('description').strip()) == 0:
                    return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'IT va internet harajati muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an IT expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='IT')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'IT va internet harajati muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class KitchenDebtExpenseView(APIView):
    """Kitchen debt expense operations (oshxona qarzi to'lovlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a kitchen debt expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'KITCHEN_DEBT'  # Force expense type to KITCHEN_DEBT

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate description is not empty (required for kitchen debt expenses)
            if not data.get('description') or len(data.get('description').strip()) == 0:
                return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'KITCHEN_DEBT',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Oshxona qarzi to\'lovi muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a kitchen debt expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='KITCHEN_DEBT')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'KITCHEN_DEBT':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data:
                if not data.get('description') or len(data.get('description').strip()) == 0:
                    return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Oshxona qarzi to\'lovi muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a kitchen debt expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='KITCHEN_DEBT')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Oshxona qarzi to\'lovi muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class WarehouseDebtExpenseView(APIView):
    """Warehouse debt expense operations (ombor qarzi to'lovlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a warehouse debt expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'WAREHOUSE_DEBT'  # Force expense type to WAREHOUSE_DEBT

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate description is not empty (required for warehouse debt expenses)
            if not data.get('description') or len(data.get('description').strip()) == 0:
                return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'WAREHOUSE_DEBT',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Ombor qarzi to\'lovi muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a warehouse debt expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='WAREHOUSE_DEBT')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'WAREHOUSE_DEBT':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data:
                if not data.get('description') or len(data.get('description').strip()) == 0:
                    return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Ombor qarzi to\'lovi muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a warehouse debt expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='WAREHOUSE_DEBT')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Ombor qarzi to\'lovi muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class ModelMaterialsExpenseView(APIView):
    """Model materials expense operations (model uchun materiallar xarajatlari)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create a model materials expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'MODEL_MATERIALS'  # Force expense type to MODEL_MATERIALS

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description', 'order_model']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate description is not empty (required for model materials expenses)
            if not data.get('description') or len(data.get('description').strip()) == 0:
                return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate order model exists
            order_model_id = data.get('order_model')
            try:
                order_model = OrderModels.objects.get(pk=order_model_id)
            except OrderModels.DoesNotExist:
                return ApiResponse.error("Belgilangan buyurtma modeli topilmadi", status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'MODEL_MATERIALS',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'order_model': order_model_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info and order model info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }
                response_data['order_model_info'] = {
                    'id': order_model.id,
                    'name': order_model.name if hasattr(order_model, 'name') else f"Model #{order_model.id}"
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Model uchun materiallar xarajati muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update a model materials expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='MODEL_MATERIALS')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'MODEL_MATERIALS':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty if provided
            if 'description' in data:
                if not data.get('description') or len(data.get('description').strip()) == 0:
                    return ApiResponse.error("Tavsif maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Validate order model exists if provided
            if 'order_model' in data:
                order_model_id = data.get('order_model')
                if not order_model_id:
                    return ApiResponse.error(
                        "Buyurtma modeli kiritilishi shart",
                        status=status.HTTP_400_BAD_REQUEST
                    )
                try:
                    OrderModels.objects.get(pk=order_model_id)
                except OrderModels.DoesNotExist:
                    return ApiResponse.error(
                        "Belgilangan buyurtma modeli topilmadi",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                # Get order model information for response
                order_model_info = None
                if updated_expense.order_model:
                    order_model = updated_expense.order_model
                    order_model_info = {
                        'id': order_model.id,
                        'name': order_model.name if hasattr(order_model, 'name') else f"Model #{order_model.id}"
                    }

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info
                response_data['order_model_info'] = order_model_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Model uchun materiallar xarajati muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete a model materials expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='MODEL_MATERIALS')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Add order model info to response
            if expense.order_model:
                order_model = expense.order_model
                expense_data['order_model_info'] = {
                    'id': order_model.id,
                    'name': order_model.name if hasattr(order_model, 'name') else f"Model #{order_model.id}"
                }

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Model uchun materiallar xarajati muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class UnexpectedExpenseView(APIView):
    """Unexpected expense operations (kutilmagan harajatlar)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create an unexpected expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'UNEXPECTED'  # Force expense type to UNEXPECTED

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Extra validation for description - should be more detailed for unexpected expenses
            description = data.get('description', '')
            if len(description) < 10:  # Minimum length for proper explanation
                return ApiResponse.error("Kutilmagan harajat uchun batafsil tavsif kiritilishi kerak (kamida 10 belgi)",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'UNEXPECTED',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required and validated for length
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Kutilmagan harajat muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update an unexpected expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='UNEXPECTED')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'UNEXPECTED':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty and detailed enough if provided
            if 'description' in data:
                if not data.get('description'):
                    return ApiResponse.error(
                        "Tavsif maydoni to'ldirilishi shart",
                        status=status.HTTP_400_BAD_REQUEST
                    )
                if len(data.get('description')) < 10:
                    return ApiResponse.error(
                        "Kutilmagan harajat uchun batafsil tavsif kiritilishi kerak (kamida 10 belgi)",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Kutilmagan harajat muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an unexpected expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='UNEXPECTED')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Kutilmagan harajat muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class OtherExpenseView(APIView):
    """Other expense operations (boshqa harajatlar)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """Create an other type expense"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'OTHER'  # Force expense type to OTHER

            # Validate required fields
            required_fields = ['income_source', 'amount', 'recipient', 'expense_date', 'description']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Extra validation for description - should be detailed for other expenses
            description = data.get('description', '')
            if len(description) < 10:  # Minimum length for proper explanation
                return ApiResponse.error(
                    "Boshqa turdagi harajat uchun batafsil tavsif kiritilishi kerak (kamida 10 belgi)",
                    status=status.HTTP_400_BAD_REQUEST)

            # Validate income source exists
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Get income source currency and ensure expense currency matches
            income_currency = income_source.currency

            # Set expense currency to match income currency
            data['currency'] = income_currency

            # Parse amount as Decimal
            try:
                amount = Decimal(str(data.get('amount', 0)))
                if amount <= 0:
                    return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                             status=status.HTTP_400_BAD_REQUEST)
            except (ValueError, InvalidOperation):
                return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Calculate UZS equivalent based on currency
            if income_currency == 'USD':
                # For USD, exchange rate is required
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                try:
                    exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                    if exchange_rate <= 0:
                        return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                    uzs_equivalent = amount * exchange_rate
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri valyuta kursi formati", status=status.HTTP_400_BAD_REQUEST)

                # Check if there's enough USD available in the income source
                available_usd = self._get_available_funds(income_source, 'USD')

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # For UZS, amount is used directly as UZS equivalent
                uzs_equivalent = amount
                exchange_rate = None

                # Check if there's enough UZS available in the income source
                available_uzs = self._get_available_funds(income_source, 'UZS')

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Get month and year from expense_date for the response
            try:
                expense_date = data.get('expense_date')
                date_obj = datetime.strptime(expense_date, '%Y-%m-%d')
                payment_month = date_obj.month
                payment_year = date_obj.year

                # Get month name in Uzbek
                month_names = {
                    1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                    5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                    9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                }
                month_name = month_names.get(payment_month)

            except (ValueError, TypeError):
                return ApiResponse.error("To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                                         status=status.HTTP_400_BAD_REQUEST)

            # Create expense data
            expense_data = {
                'expense_type': 'OTHER',
                'amount': amount,
                'currency': income_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient': data.get('recipient'),
                'recipient_employee': data.get('recipient_employee'),
                'expense_date': expense_date,
                'description': data.get('description'),  # Description is required and validated for length
                'created_by': request.user.employee.id
            }

            # Add exchange rate if USD
            if income_currency == 'USD' and exchange_rate is not None:
                expense_data['exchange_rate'] = exchange_rate

            # Add reference number if provided
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # Update income source remaining amount
                income_source.update_remaining_amount()

                # Prepare response data with payment month info
                response_data = expense_serializer.data
                response_data['payment_info'] = {
                    'payment_month': payment_month,
                    'payment_month_name': month_name,
                    'payment_year': payment_year
                }

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Boshqa turdagi harajat muvaffaqiyatli yaratildi'
                }, status=status.HTTP_201_CREATED)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update an other type expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='OTHER')

            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Validate that we're not trying to change expense_type
            if data.get('expense_type') and data.get('expense_type') != 'OTHER':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Validate description is not empty and detailed enough if provided
            if 'description' in data:
                if not data.get('description'):
                    return ApiResponse.error(
                        "Tavsif maydoni to'ldirilishi shart",
                        status=status.HTTP_400_BAD_REQUEST
                    )
                if len(data.get('description')) < 10:
                    return ApiResponse.error(
                        "Boshqa turdagi harajat uchun batafsil tavsif kiritilishi kerak (kamida 10 belgi)",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Prevent currency change - currency must match income source
            if 'currency' in data:
                del data['currency']  # Remove currency from data to prevent change

            # Store original values for comparison
            old_amount = expense.amount
            old_income_source = expense.income_source
            old_currency = expense.currency

            # Handle amount change
            new_amount = None
            if 'amount' in data:
                try:
                    new_amount = Decimal(str(data.get('amount', 0)))
                    if new_amount <= 0:
                        return ApiResponse.error("Xarajat miqdori noldan katta bo'lishi kerak",
                                                 status=status.HTTP_400_BAD_REQUEST)
                except (ValueError, InvalidOperation):
                    return ApiResponse.error("Noto'g'ri miqdor formati", status=status.HTTP_400_BAD_REQUEST)

            # Handle new income source if changed
            new_income_source = None
            if 'income_source' in data and int(data['income_source']) != expense.income_source.id:
                new_income_source = get_object_or_404(Income, pk=data['income_source'], branch_id=branch_id)

                # Check if the new income source has the same currency as the expense
                if new_income_source.currency != old_currency:
                    return ApiResponse.error(
                        f"Yangi kirim manbasi valyutasi ({new_income_source.currency}) chiqim valyutasi ({old_currency}) bilan mos kelishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Calculate new UZS equivalent if amount or exchange_rate changes
            if 'amount' in data or 'exchange_rate' in data:
                current_amount = new_amount if new_amount is not None else old_amount
                current_income_source = new_income_source if new_income_source is not None else old_income_source

                if old_currency == 'USD':
                    # For USD, update exchange rate if provided
                    exchange_rate = None
                    if 'exchange_rate' in data:
                        try:
                            exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                            if exchange_rate <= 0:
                                return ApiResponse.error("Valyuta kursi noldan katta bo'lishi kerak",
                                                         status=status.HTTP_400_BAD_REQUEST)
                        except (ValueError, InvalidOperation):
                            return ApiResponse.error("Noto'g'ri valyuta kursi formati",
                                                     status=status.HTTP_400_BAD_REQUEST)
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    data['uzs_equivalent'] = current_amount * exchange_rate
                    data['exchange_rate'] = exchange_rate

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_usd = self._get_available_funds(current_income_source, 'USD', expense.id)

                        if available_usd < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # For UZS, amount is used directly as UZS equivalent
                    data['uzs_equivalent'] = current_amount

                    # Calculate amount difference for validation
                    amount_difference = current_amount - old_amount if new_amount is not None else Decimal('0')

                    # Check available funds if amount is increasing
                    if amount_difference > 0:
                        available_uzs = self._get_available_funds(current_income_source, 'UZS', expense.id)

                        if available_uzs < amount_difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Handle income source change without amount change
            if new_income_source and 'amount' not in data:
                # Check if there's enough funds in the new income source
                if old_currency == 'USD':
                    available_usd = self._get_available_funds(new_income_source, 'USD')
                    if available_usd < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    available_uzs = self._get_available_funds(new_income_source, 'UZS')
                    if available_uzs < old_amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Update expense
            serializer = ExpenseSerializer(expense, data=data, partial=True)
            if serializer.is_valid():
                updated_expense = serializer.save()

                # Update income source remaining amounts
                if new_income_source:
                    old_income_source.update_remaining_amount()
                    new_income_source.update_remaining_amount()
                else:
                    updated_expense.income_source.update_remaining_amount()

                # Extract payment month information for response
                try:
                    expense_date = updated_expense.expense_date
                    payment_month = expense_date.month
                    payment_year = expense_date.year

                    # Get month name in Uzbek
                    month_names = {
                        1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
                        5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
                        9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
                    }
                    month_name = month_names.get(payment_month)

                    payment_info = {
                        'payment_month': payment_month,
                        'payment_month_name': month_name,
                        'payment_year': payment_year
                    }
                except Exception:
                    payment_info = None

                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['payment_info'] = payment_info

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Boshqa turdagi harajat muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an other type expense"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='OTHER')

            # Store data for the response
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # Delete the expense
            expense.delete()

            # Update income source remaining amount
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Boshqa turdagi harajat muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))

    def _get_available_funds(self, income_source, currency, exclude_expense_id=None):
        """
        Helper method to calculate available funds for an income source

        Args:
            income_source: Income source model instance
            currency: Currency to check ('USD' or 'UZS')
            exclude_expense_id: Optional ID of expense to exclude from calculation (for updates)

        Returns:
            Decimal: Available amount in the specified currency
        """
        # Build base query
        expenses_query = Expense.objects.filter(
            income_source=income_source,
            currency=currency
        )

        # Exclude current expense if updating
        if exclude_expense_id:
            expenses_query = expenses_query.exclude(id=exclude_expense_id)

        # Get total expenses
        total_expenses = expenses_query.aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Calculate available amount
        if income_source.currency != currency:
            # If currencies don't match, no funds are available
            return Decimal('0')

        # Return available amount
        return income_source.amount - total_expenses


class ExpenseListView(APIView):
    """Chiqimlar ro'yxatini statistikalar bilan olish"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, pk=None):
        try:
            if pk:
                expense = get_object_or_404(Expense, pk=pk)
                data = ExpenseDetailSerializer(expense).data
                return ApiResponse.success(data)
            branch_id = request.branch_id

            # Filtrlash uchun so'rov parametrlarini olish
            expense_type = request.query_params.get('expense_type', None)
            from_date = request.query_params.get('from_date', None)
            to_date = request.query_params.get('to_date', None)
            recipient = request.query_params.get('recipient', None)

            # Chiqimlar uchun asosiy so'rov
            expenses_query = Expense.objects.filter(branch_id=branch_id)

            # Agar parametrlar berilgan bo'lsa, filtrlash
            if expense_type:
                expenses_query = expenses_query.filter(expense_type=expense_type)
            if from_date:
                expenses_query = expenses_query.filter(expense_date__gte=from_date)
            if to_date:
                expenses_query = expenses_query.filter(expense_date__lte=to_date)
            if recipient:
                expenses_query = expenses_query.filter(
                    recipient_employee__name__icontains=recipient) | expenses_query.filter(
                    recipient__icontains=recipient)

            # Barcha chiqimlarni olish
            expenses = expenses_query.order_by('-expense_date')

            # UZS va USD bo'yicha umumiy summani hisoblash
            total_uzs = expenses_query.filter(currency='UZS').aggregate(Sum('amount'))['amount__sum'] or 0
            total_usd = expenses_query.filter(currency='USD').aggregate(Sum('amount'))['amount__sum'] or 0

            # Chiqimlar umumiy sonini hisoblash
            total_expenses_count = expenses_query.count()

            # Chiqim turlari bo'yicha taqsimlanishni olish
            expense_types_stats = expenses_query.values('expense_type').annotate(
                count=Count('id'),
                total=Sum('uzs_equivalent')
            ).order_by('-total')

            # So'nggi 7 kundagi chiqimlarni olish
            one_week_ago = timezone.now().date() - timezone.timedelta(days=7)
            recent_expenses = expenses_query.filter(expense_date__gte=one_week_ago).aggregate(
                count=Count('id'),
                total=Sum('uzs_equivalent')
            )

            # Oylik statistikani olish
            current_year = timezone.now().year
            # monthly_stats = expenses_query.filter(expense_date__year=current_year).annotate(
            #     month=TruncMonth('expense_date')
            # ).values('month').annotate(
            #     count=Count('id'),
            #     total=Sum('uzs_equivalent')
            # ).order_by('month')

            # Javob uchun chiqim ma'lumotlarini formatlash
            expense_data = []
            for expense in expenses:
                recipient_name = expense.recipient_employee.name if expense.recipient_employee else expense.recipient
                expense_data.append({
                    "id": expense.id,
                    "expense_type": expense.expense_type,
                    "income_id": expense.income_source_id,
                    "income_name": expense.income_source.reference_number,
                    "expense_type_display": dict(expense.EXPENSE_TYPES).get(expense.expense_type),
                    "amount": expense.amount,
                    "currency": expense.currency,
                    "uzs_equivalent": expense.uzs_equivalent,
                    "expense_date": expense.expense_date,
                    "recipient": recipient_name,
                    "description": expense.description,
                    "reference_number": expense.reference_number,
                    "created_at": expense.created_at,
                    "created_by": expense.created_by.name,
                })

            # Javob ma'lumotlarini tuzish
            data = {
                "expenses": expense_data,
                "statistics": {
                    "total_uzs": total_uzs,
                    "total_usd": total_usd,
                    "total_uzs_equivalent": expenses_query.aggregate(Sum('uzs_equivalent'))['uzs_equivalent__sum'] or 0,
                    "total_count": total_expenses_count,
                    "expense_types": list(expense_types_stats),
                    "recent_expenses": {
                        "count": recent_expenses['count'] or 0,
                        "total": recent_expenses['total'] or 0,
                    }
                }
            }

            return ApiResponse.success(data)
        except Expense.DoesNotExist:
            return ApiResponse.error("Expense not found")
        except Exception as e:
            return ApiResponse.error(str(e))


class EmployeeLoanView(APIView):
    """Employee loan operations (hodimga qarz berish)"""
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def _check_employee_eligibility(self, employee_id):
        """
        Hodim qarz olishga haqli yoki yo'qligini tekshirish
        (hodim kamida 3 oy ishlashi kerak)
        """
        from employer.models.models import Employees, Attendance
        from datetime import timedelta

        try:
            employee = Employees.objects.get(id=employee_id)

            # Bugungi sana
            today = datetime.now().date()

            # 3 oy oldingi sana (taxminan 90 kun)
            three_months_ago = today - timedelta(days=90)

            # Attendance jadvalidan so'nggi 3 oy davomida ishga kelgan kunlar sonini tekshirish
            attendance_count = Attendance.objects.filter(
                employee=employee,
                date__gte=three_months_ago,
                # Faqat kelgan kunlarni hisoblash
            ).filter(~Q(status='ABSENT')).count()

            # Agar hodim kamida 60 kun ishga kelgan bo'lsa (taxminan 3 oylik ish kunlari)
            if attendance_count < 60:
                return False, f"Hodim so'nggi 3 oyda kamida 60 kun ishlashi kerak (hozir {attendance_count} kun)"

            # Faol hodimmi tekshirish
            if employee.status != 'ACTIVE':
                return False, "Faqat faol hodimlarga qarz beriladi"

            # Qarz to'lash qobiliyatini tekshirish - masalan, boshqa qarzlar
            active_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            ).count()

            if active_loans > 0:
                return False, "Hodimda to'lanmagan qarzlar mavjud"

            return True, "Hodim qarz olishga haqli"

        except Employees.DoesNotExist:
            return False, "Hodim topilmadi"

    @transaction.atomic
    def post(self, request):
        """Create an employee loan"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id
            data['created_by'] = request.user.employee.id
            data['expense_type'] = 'LOAN'  # Chiqim turi - qarz berish

            # Majburiy maydonlarni tekshirish
            required_fields = ['income_source', 'amount', 'recipient_employee', 'expense_date', 'due_date']
            for field in required_fields:
                if not data.get(field):
                    return ApiResponse.error(f"{field} maydoni to'ldirilishi shart", status=status.HTTP_400_BAD_REQUEST)

            # Recipient employee haqiqiy borligini tekshirish
            employee_id = data.get('recipient_employee')

            # Hodim qarz olishga haqli yoki yo'qligini tekshirish
            eligible, message = self._check_employee_eligibility(employee_id)
            if not eligible:
                return ApiResponse.error(message, status=status.HTTP_400_BAD_REQUEST)

            # Kirim manbasi borligini tekshirish
            income_source_id = data.get('income_source')
            income_source = get_object_or_404(Income, pk=income_source_id, branch_id=request.branch_id)

            # Miqdorni va valyutani tekshirish
            amount = Decimal(str(data.get('amount', 0)))

            # Miqdor 0 dan kattami tekshirish
            if amount <= 0:
                return ApiResponse.error("Qarz miqdori 0 dan katta bo'lishi kerak", status=status.HTTP_400_BAD_REQUEST)

            # Valyutani income manbasidan olish
            income_currency = income_source.currency
            request_currency = data.get('currency', income_currency)

            # Valyuta bo'yicha UZS ekvivalentini hisoblash
            if request_currency == 'USD':
                if not data.get('exchange_rate'):
                    return ApiResponse.error("USD to'lovi uchun valyuta kursi kiritilishi shart",
                                             status=status.HTTP_400_BAD_REQUEST)

                exchange_rate = Decimal(str(data.get('exchange_rate', 0)))
                uzs_equivalent = amount * exchange_rate

                # Income source'dagi mavjud USD mablag'larni tekshirish
                total_usd_expenses = Expense.objects.filter(
                    income_source=income_source,
                    currency='USD'
                ).aggregate(total=Sum('amount'))['total'] or 0

                available_usd = income_source.amount - total_usd_expenses

                if available_usd < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # UZS chiqimi uchun to'g'ridan-to'g'ri amount ishlatiladi
                uzs_equivalent = amount

                # UZS kirim uchun UZS xarajatlarni tekshirish
                total_uzs_expenses = Expense.objects.filter(
                    income_source=income_source,
                    currency='UZS'
                ).aggregate(total=Sum('amount'))['total'] or 0

                available_uzs = income_source.amount - total_uzs_expenses

                if available_uzs < amount:
                    return ApiResponse.error(
                        f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Qaytarish sanasini tekshirish
            try:
                due_date_str = data.get('due_date')
                due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
                expense_date = datetime.strptime(data.get('expense_date'), '%Y-%m-%d').date()

                # Qaytarish sanasi qarz berilgan sanadan keyin bo'lishi kerak
                if due_date <= expense_date:
                    return ApiResponse.error(
                        "Qaytarish sanasi qarz berilgan sanadan keyin bo'lishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Qaytarish muddati 6 oydan oshmsligi kerak (taxminan 180 kun)
                if (due_date - expense_date).days > 180:
                    return ApiResponse.error(
                        "Qaytarish muddati 6 oydan oshmasligi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            except (ValueError, TypeError):
                return ApiResponse.error(
                    "To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Chiqim ma'lumotlarini tayyorlash
            expense_data = {
                'expense_type': 'LOAN',
                'amount': amount,
                'currency': request_currency,
                'uzs_equivalent': uzs_equivalent,
                'branch': request.branch_id,
                'income_source': income_source_id,
                'recipient_employee': employee_id,
                'expense_date': data.get('expense_date'),
                'description': data.get('description') or f"Hodimga berilgan qarz",
                'created_by': request.user.employee.id
            }

            # Agar USD bo'lsa valyuta kursini qo'shish
            if request_currency == 'USD':
                expense_data['exchange_rate'] = exchange_rate

            # Reference number mavjud bo'lsa qo'shish
            if data.get('reference_number'):
                expense_data['reference_number'] = data.get('reference_number')

            # Chiqimni yaratish
            expense_serializer = ExpenseSerializer(data=expense_data)
            if expense_serializer.is_valid():
                expense = expense_serializer.save()

                # EmployeeLoan modelini to'ldirish
                loan_data = {
                    'employee': employee_id,
                    'amount': amount,
                    'expense': expense.id,
                    'loan_date': data.get('expense_date'),
                    'due_date': due_date_str,
                    'description': data.get('description') or "Hodimga berilgan qarz",
                    'paid_amount': 0,
                    'remaining_amount': amount,
                    'repayment_method': data.get('repayment_method', 'CASH_PAYMENT'),
                    'created_by': request.user.employee.id
                }

                loan_serializer = EmployeeLoanSerializer(data=loan_data)
                if loan_serializer.is_valid():
                    loan = loan_serializer.save()

                    # Javob uchun tegishli ma'lumotlarni tayyorlash
                    response_data = ExpenseDetailSerializer(expense).data
                    response_data['loan'] = loan_serializer.data

                    return ApiResponse.success({
                        'expense': response_data,
                        'message': 'Hodimga qarz muvaffaqiyatli berildi'
                    }, status=status.HTTP_201_CREATED)

                # Agar qarz yaratishda xato bo'lsa, chiqimni ham o'chirish
                expense.delete()
                return ApiResponse.error(loan_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Update an employee loan"""
        try:
            branch_id = request.branch_id
            # Qarz emas, chiqimni topamiz (ExpenseType=LOAN)
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='LOAN')

            # Qarzni topish
            try:
                loan = EmployeeLoan.objects.get(expense=expense)
            except EmployeeLoan.DoesNotExist:
                return ApiResponse.error("Qarz topilmadi", status=status.HTTP_404_NOT_FOUND)

            # Ma'lumotlar
            data = request.data.copy()
            data['updated_by'] = request.user.employee.id

            # Chiqim turini o'zgartirmaslikni tekshirish
            if data.get('expense_type') and data.get('expense_type') != 'LOAN':
                return ApiResponse.error(
                    "Chiqim turini o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Faqat muayyan maydonlarni o'zgartirishga ruxsat berish
            allowed_fields = ['amount', 'due_date', 'description', 'exchange_rate', 'income_source']
            update_data = {k: v for k, v in data.items() if k in allowed_fields}

            # Qarz statusi to'langan bo'lsa, o'zgartirish mumkin emas
            if loan.status == 'PAID':
                return ApiResponse.error(
                    "To'langan qarzni o'zgartirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Miqdorni o'zgartirish bo'lsa, qarz bo'yicha qolgan miqdorni ham o'zgartirish kerak
            if 'amount' in update_data:
                old_amount = expense.amount
                new_amount = Decimal(str(update_data['amount']))

                # To'langan miqdordan kam bo'lmasligi kerak
                if new_amount < loan.paid_amount:
                    return ApiResponse.error(
                        f"Yangi miqdor ({new_amount}) to'langan miqdordan ({loan.paid_amount}) kam bo'lishi mumkin emas",
                        status=status.HTTP_400_BAD_REQUEST
                    )

                # Qolgan miqdorni hisoblash
                difference = new_amount - old_amount
                loan.remaining_amount += difference
                loan.amount = new_amount

                # Valyutani tekshirish
                currency = expense.currency
                if currency == 'USD':
                    # USD chiqim uchun exchange_rate kerak
                    exchange_rate = None
                    if 'exchange_rate' in update_data:
                        exchange_rate = Decimal(str(update_data['exchange_rate']))
                    elif expense.exchange_rate:
                        exchange_rate = expense.exchange_rate
                    else:
                        return ApiResponse.error(
                            "USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    new_uzs_equivalent = new_amount * exchange_rate
                    update_data['uzs_equivalent'] = new_uzs_equivalent

                    # Yetarli USD bor-yo'qligini tekshirish
                    if difference > 0:
                        # Kirim manbasidagi mavjud USD mablag'larni tekshirish
                        total_usd_expenses = Expense.objects.filter(
                            income_source=expense.income_source,
                            currency='USD'
                        ).exclude(id=expense.id).aggregate(total=Sum('amount'))['total'] or 0

                        available_usd = expense.income_source.amount - total_usd_expenses

                        if available_usd < difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                                status=status.HTTP_400_BAD_REQUEST
                            )
                else:
                    # UZS chiqimi uchun to'g'ridan-to'g'ri amount ishlatiladi
                    update_data['uzs_equivalent'] = new_amount

                    # UZS qoldig'ini tekshirish
                    if difference > 0:
                        # Kirim manbasidagi mavjud UZS mablag'larni tekshirish
                        total_uzs_expenses = Expense.objects.filter(
                            income_source=expense.income_source,
                            currency='UZS'
                        ).exclude(id=expense.id).aggregate(total=Sum('amount'))['total'] or 0

                        available_uzs = expense.income_source.amount - total_uzs_expenses

                        if available_uzs < difference:
                            return ApiResponse.error(
                                f"Kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                                status=status.HTTP_400_BAD_REQUEST
                            )

            # Qaytarish sanasini tekshirish
            if 'due_date' in update_data:
                try:
                    due_date_str = update_data['due_date']
                    due_date = datetime.strptime(due_date_str, '%Y-%m-%d').date()
                    expense_date = expense.expense_date

                    # Qaytarish sanasi qarz berilgan sanadan keyin bo'lishi kerak
                    if due_date <= expense_date:
                        return ApiResponse.error(
                            "Qaytarish sanasi qarz berilgan sanadan keyin bo'lishi kerak",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    # Qaytarish muddati 6 oydan oshmsligi kerak (taxminan 180 kun)
                    if (due_date - expense_date).days > 180:
                        return ApiResponse.error(
                            "Qaytarish muddati 6 oydan oshmasligi kerak",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    # Qarz modeliga ham yangi sanani qo'shish
                    loan.due_date = due_date

                except (ValueError, TypeError):
                    return ApiResponse.error(
                        "To'g'ri sana formati (YYYY-MM-DD) kiritilishi kerak",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Kirim manbasi o'zgartirilgan bo'lsa
            if 'income_source' in update_data and int(update_data['income_source']) != expense.income_source.id:
                old_income_source = expense.income_source
                new_income_source = get_object_or_404(Income, pk=update_data['income_source'], branch_id=branch_id)

                # Yangi income source'da yetarli mablag' bor-yo'qligini tekshirish
                if expense.currency == 'USD':
                    # USD chiqimi uchun
                    total_usd_expenses = Expense.objects.filter(
                        income_source=new_income_source,
                        currency='USD'
                    ).aggregate(total=Sum('amount'))['total'] or 0

                    available_usd = new_income_source.amount - total_usd_expenses

                    if available_usd < expense.amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli USD mablag' yo'q. Mavjud: {available_usd}",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                else:
                    # UZS chiqimi uchun
                    total_uzs_expenses = Expense.objects.filter(
                        income_source=new_income_source,
                        currency='UZS'
                    ).aggregate(total=Sum('amount'))['total'] or 0

                    available_uzs = new_income_source.amount - total_uzs_expenses

                    if available_uzs < expense.amount:
                        return ApiResponse.error(
                            f"Yangi kirim manbasida yetarli so'm mablag' yo'q. Mavjud: {available_uzs}",
                            status=status.HTTP_400_BAD_REQUEST
                        )

            # Description mavjud bo'lsa qarz uchun ham yangilash
            if 'description' in update_data:
                loan.description = update_data['description']

            # Chiqimni yangilash
            expense_serializer = ExpenseSerializer(expense, data=update_data, partial=True)
            if expense_serializer.is_valid():
                updated_expense = expense_serializer.save()

                # Qarzni saqlash
                loan.save()

                # Agar amount yoki income source o'zgargan bo'lsa, qoldiqlarni yangilash
                if 'amount' in update_data or 'exchange_rate' in update_data or 'income_source' in update_data:
                    if 'income_source' in update_data and int(update_data['income_source']) != expense.income_source.id:
                        # Eski va yangi income source'larni yangilash
                        old_income_source.update_remaining_amount()
                        new_income_source.update_remaining_amount()
                    else:
                        # Faqat joriy income source'ni yangilash
                        updated_expense.income_source.update_remaining_amount()

                # Javob uchun ma'lumotlarni tayyorlash
                response_data = ExpenseDetailSerializer(updated_expense).data
                response_data['loan'] = EmployeeLoanSerializer(loan).data

                return ApiResponse.success({
                    'expense': response_data,
                    'message': 'Hodim qarzi muvaffaqiyatli yangilandi'
                })

            return ApiResponse.error(expense_serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """Delete an employee loan"""
        try:
            branch_id = request.branch_id
            expense = get_object_or_404(Expense, pk=pk, branch_id=branch_id, expense_type='LOAN')

            # Qarzni topish
            try:
                loan = EmployeeLoan.objects.get(expense=expense)
            except EmployeeLoan.DoesNotExist:
                return ApiResponse.error("Qarz topilmadi", status=status.HTTP_404_NOT_FOUND)

            # Qarz to'langan bo'lsa o'chirish mumkin emas
            if loan.status == 'PAID':
                return ApiResponse.error(
                    "To'langan qarzni o'chirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Qisman to'langan bo'lsa o'chirish mumkin emas
            if loan.paid_amount > 0:
                return ApiResponse.error(
                    "Qisman to'langan qarzni o'chirish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Ma'lumotlarni saqlash
            expense_data = ExpenseDetailSerializer(expense).data
            income_source = expense.income_source

            # O'chirish
            loan.delete()
            expense.delete()

            # Income source qoldig'ini yangilash
            income_source.update_remaining_amount()

            return ApiResponse.success({
                'deleted_expense': expense_data,
                'message': 'Hodim qarzi muvaffaqiyatli o\'chirildi'
            })

        except Exception as e:
            return ApiResponse.error(str(e))
