from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.salary import IncomeSerializer, IncomeDetailSerializer
from employer.models.salary import Income, Expense, AvailableFunds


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

                # Get all expenses related to this income

                # Prepare expense data with categorization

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

                # Pagination

                # Get count before slicing
                total_count = incomes.count()

                # Apply pagination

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

                remaining_uzs = Income.objects.filter(
                    branch_id=branch_id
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
                        'remaining_funds': remaining_uzs,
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

            # Set remaining_amount to equal uzs_equivalent initially
            if data.get('uzs_equivalent'):
                data['remaining_amount'] = data.get('uzs_equivalent')
            elif data.get('amount') and data.get('currency') == 'UZS':
                data['remaining_amount'] = data.get('amount')
                data['uzs_equivalent'] = data.get('amount')

            # Set income date to now if not provided
            if not data.get('income_date'):
                data['income_date'] = timezone.now().date()
            print(data.get('income_date'))
            serializer = IncomeSerializer(data=data)
            if serializer.is_valid():
                print(serializer)
                income = serializer.save()
                print('asd')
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

            # Set remaining_amount equal to uzs_equivalent since no expenses
            if 'uzs_equivalent' in data:
                data['remaining_amount'] = data['uzs_equivalent']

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

            # Check if income has linked expenses
            has_expenses = Expense.objects.filter(income_source=income).exists()

            if has_expenses:
                # If has expenses, only allow updates to certain fields
                allowed_fields = ['description', 'reference_number']

                # Filter out non-allowed fields
                for field in list(data.keys()):
                    if field not in allowed_fields and field != 'updated_by':
                        data.pop(field)

                if not data:
                    return ApiResponse.error(
                        "Bu kirim allaqachon ishlatilgan. Faqat izoh va hujjat raqamini o'zgartirish mumkin.",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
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

                # Set remaining_amount equal to uzs_equivalent since no expenses
                if 'uzs_equivalent' in data:
                    data['remaining_amount'] = data['uzs_equivalent']

            serializer = IncomeSerializer(income, data=data, partial=True)
            if serializer.is_valid():
                updated_income = serializer.save()

                # Update available funds if amount-related fields were updated
                if any(field in data for field in ['amount', 'currency', 'exchange_rate', 'uzs_equivalent']):
                    self._update_available_funds(branch_id)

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
