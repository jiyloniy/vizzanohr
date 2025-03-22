from django.db import transaction
from django.db.models import Q
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.salary import EmployeeBalanceSerializer
from employer.api.serializer.salarypayment import SalaryPaymentSerializer, EmployeeAdvanceSerializer
from employer.models.mdoels2 import OrderModels
from employer.models.models import Employees, Departament
from employer.models.salary import EmployeeBalance, Salary, SalaryPayment, EmployeeAdvance
from employer.models.salary import Income
from employer.models.salary import OrderModelBalance, OrderModelSalaryPayment, Expense


class EmployeePaymentView(APIView):
    """
    Xodimlar uchun to'lovlar (oylik va avans) boshqarish API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def _check_order_model(self, order_model_id, amount):
        """
        OrderModel mavjudligini va yetarli balansga ega ekanligini tekshirish
        """
        if not order_model_id:
            return None, None

        order_model = get_object_or_404(OrderModels, id=order_model_id)

        # OrderModel balansini tekshirish va yaratish
        model_balance, created = OrderModelBalance.objects.get_or_create(
            order_model=order_model,
            defaults={
                'initial_budget': order_model.rasxod * order_model.order.quantity,
                'remaining_balance': order_model.rasxod * order_model.order.quantity
            }
        )

        # OrderModel balansida yetarli mablag' borligini tekshirish
        if model_balance.remaining_balance < amount:
            raise ValueError(
                f"OrderModel balansida yetarli mablag' yo'q: Mavjud {model_balance.remaining_balance}, Kerak {amount}"
            )

        return order_model, model_balance

    @transaction.atomic
    def post(self, request):
        """
        Xodimga to'lov yaratish (oylik yoki avans)

        Request Body:
        {
            "payment_mode": "SALARY",  // SALARY yoki ADVANCE - to'lov turini belgilaydi
            "employee_id": 123,        // Xodim ID
            "amount": 2000000,         // To'lov miqdori

            // Oylik to'lovlari uchun
            "payment_type": "SALARY",  // SALARY, BONUS
            "period_type": "MONTHLY",  // MONTHLY, WEEKLY, DAILY, CUSTOM
            "period_start": "2023-01-01",  // ixtiyoriy
            "period_end": "2023-01-31",    // ixtiyoriy
            "month": 1,                    // oy raqami
            "year": 2023,                  // yil

            // Avans to'lovlari uchun
            "advance_type": "MONTH",  // MONTH, PERIOD, GENERAL
            "target_payment_period": "April 2023",  // Avans qaysi oylik to'lovidan ushlab qolinadi

            // Umumiy maydonlar
            "order_model_id": 45,     // Ixtiyoriy - to'lov model hisobidan amalga oshirilsa
            "income_id": 78,          // Majburiy - To'lov manbasi
            "description": "Yanvar 2023 uchun oylik maosh"
        }
        """
        # Tranzaksiyani boshlash uchun saqlash nuqtasini yaratamiz
        sid = transaction.savepoint()

        try:
            # Umumiy ma'lumotlarni olish
            payment_mode = request.data.get('payment_mode')
            if not payment_mode or payment_mode not in ['SALARY', 'ADVANCE']:
                return ApiResponse.error("To'lov turi (SALARY yoki ADVANCE) ko'rsatilishi kerak")

            employee_id = request.data.get('employee_id')
            amount = request.data.get('amount')
            order_model_id = request.data.get('order_model_id')
            income_id = request.data.get('income_id')
            description = request.data.get('description', '')
            if not order_model_id:
                return ApiResponse.error("Model kiritilishi kerak")
            # Majburiy maydonlarni tekshirish
            if not employee_id or not amount:
                return ApiResponse.error("Xodim ID va to'lov miqdori majburiy")

            if not income_id:
                return ApiResponse.error("To'lov manbasi (income_id) ko'rsatilishi kerak")

            # Summani float formatiga o'tkazish
            try:
                amount = float(amount)
            except (ValueError, TypeError):
                return ApiResponse.error("Noto'g'ri summa formati")

            # Bog'liq obyektlarni olish
            employee = get_object_or_404(Employees, id=employee_id)
            income = get_object_or_404(Income, id=income_id)
            created_by = request.user.employee

            # OrderModel tekshirish va balansini olish
            try:
                order_model, model_balance = self._check_order_model(order_model_id, amount)
            except ValueError as e:
                transaction.savepoint_rollback(sid)
                return ApiResponse.error(str(e))

            # Income manbasi valyutasini va yetarli mablag' borligini tekshirish
            # To'lov har doim income valyutasida amalga oshiriladi
            if income.remaining_amount < amount:
                transaction.savepoint_rollback(sid)
                return ApiResponse.error(
                    f"Income manbasida yetarli {income.currency} yo'q: Mavjud {income.remaining_amount}, Kerak {amount}"
                )

            # To'lov turiga qarab har xil amallarni bajarish
            if payment_mode == 'SALARY':
                # Oylik to'lovi uchun maxsus maydonlarni olish
                payment_type = request.data.get('payment_type', 'SALARY')
                period_type = request.data.get('period_type', 'MONTHLY')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')
                month = request.data.get('month')
                year = request.data.get('year')

                # Expense (xarajat) yozuvini yaratish
                expense = Expense.objects.create(
                    expense_type='SALARY' if payment_type == 'SALARY' else 'BONUS',
                    amount=amount,
                    currency=income.currency,  # Income valyutasidan olish
                    uzs_equivalent=amount if income.currency == 'UZS' else amount * income.exchange_rate,
                    exchange_rate=income.exchange_rate if income.currency == 'USD' else None,
                    branch=employee.branch,
                    income_source=income,
                    order_model=order_model,
                    recipient_employee=employee,
                    expense_date=period_end or period_start or timezone.now().date(),
                    description=description,
                    created_by=created_by
                )

                # Oylik to'lovi yozuvini yaratish
                payment = SalaryPayment.objects.create(
                    employee=employee,
                    payment_type=payment_type,
                    amount=amount,
                    period_type=period_type,
                    period_start=period_start,
                    period_end=period_end,
                    month=month,
                    year=year,
                    expense=expense,
                    order_model=order_model,
                    payment_date=timezone.now(),
                    description=description,
                    created_by=created_by
                )

                # Avanslarni tekshirish va ushlab qolish
                active_advances = EmployeeAdvance.objects.filter(
                    employee=employee,
                    is_deducted=False
                )

                # Ushlab qolish kerak bo'lgan avanslar
                for advance in active_advances:
                    # Agar avans konkret oyga belgilangan bo'lsa
                    if (advance.target_payment_period and
                            (month and year) and
                            advance.target_payment_period == f"{month}/{year}"):
                        # Avansni ushlab qolingan deb belgilash
                        advance.is_deducted = True
                        advance.save()

                # OrderModelSalaryPayment yaratish (agar order_model mavjud bo'lsa)
                if order_model:
                    OrderModelSalaryPayment.objects.create(
                        order_model=order_model,
                        payment_type=payment_type,
                        amount=amount,
                        payment_date=timezone.now().date(),
                        expense=expense,
                        employee=employee,
                        description=description,
                        created_by=created_by
                    )

                # Javob uchun ma'lumotlarni tayyorlash
                result = SalaryPaymentSerializer(payment).data
                message = "Oylik to'lovi muvaffaqiyatli yaratildi"

            else:  # payment_mode == 'ADVANCE'
                # Avans uchun maxsus maydonlarni olish
                advance_type = request.data.get('advance_type', 'GENERAL')
                target_payment_period = request.data.get('target_payment_period', '')
                month = request.data.get('month')
                year = request.data.get('year')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')

                # Avans turi bo'yicha maydonlarni tekshirish
                if advance_type == 'MONTH' and (not month or not year):
                    return ApiResponse.error("'MONTH' avans turi uchun oy va yil ko'rsatilishi shart")

                if advance_type == 'PERIOD' and (not period_start or not period_end):
                    return ApiResponse.error("'PERIOD' avans turi uchun davr boshi va oxiri ko'rsatilishi shart")

                # Expense (xarajat) yozuvini yaratish
                expense = Expense.objects.create(
                    expense_type='ADVANCE',
                    amount=amount,
                    currency=income.currency,  # Income valyutasidan olish
                    uzs_equivalent=amount if income.currency == 'UZS' else amount * income.exchange_rate,
                    exchange_rate=income.exchange_rate if income.currency == 'USD' else None,
                    branch=employee.branch,
                    income_source=income,
                    order_model=order_model,
                    recipient_employee=employee,
                    expense_date=timezone.now().date(),
                    description=description,
                    created_by=created_by
                )

                # Avans yozuvini yaratish
                advance = EmployeeAdvance.objects.create(
                    employee=employee,
                    amount=amount,
                    advance_type=advance_type,
                    month=month if advance_type == 'MONTH' else None,
                    year=year if advance_type == 'MONTH' else None,
                    period_start=period_start if advance_type == 'PERIOD' else None,
                    period_end=period_end if advance_type == 'PERIOD' else None,
                    expense=expense,
                    order_model=order_model,
                    advance_date=timezone.now(),
                    description=description,
                    is_deducted=False,
                    created_by=created_by,
                    target_payment_period=target_payment_period
                )

                # OrderModelSalaryPayment yaratish (agar order_model mavjud bo'lsa)
                if order_model:
                    OrderModelSalaryPayment.objects.create(
                        order_model=order_model,
                        payment_type='ADVANCE',
                        amount=amount,
                        payment_date=timezone.now().date(),
                        expense=expense,
                        employee=employee,
                        description=description,
                        created_by=created_by
                    )

                # Javob uchun ma'lumotlarni tayyorlash
                result = EmployeeAdvanceSerializer(advance).data
                message = "Avans to'lovi muvaffaqiyatli yaratildi"

            # Xodim balansini yangilash
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={
                    'total_earned': 0,
                    'total_paid': 0,
                    'current_balance': 0
                }
            )
            employee_balance.update_balance()

            # OrderModel balansini yangilash (agar mavjud bo'lsa)
            if order_model and model_balance:
                model_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash
            income.update_remaining_amount()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success(message, result)

        except Exception as e:
            # Xato yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"To'lovni yaratishda xatolik: {str(e)}")

    @transaction.atomic
    def patch(self, request, pk):
        """
        Mavjud to'lovni yangilash (oylik yoki avans)

        URL Parameters:
        - pk: Yangilanayotgan to'lov ID si
        - payment_mode: To'lov turi (SALARY yoki ADVANCE)

        Request Body:
        {
            // Umumiy maydonlar
            "amount": 2500000,                // Yangi summa
            "order_model_id": 46,             // Yangi order model ID
            "description": "Yangilangan izoh", // Yangi izoh

            // Oylik to'lovlari uchun
            "payment_type": "SALARY",  // SALARY, BONUS
            "period_type": "MONTHLY",  // MONTHLY, WEEKLY, DAILY, CUSTOM
            "period_start": "2023-01-01",
            "period_end": "2023-01-31",
            "month": 1,
            "year": 2023,

            // Avans to'lovlari uchun
            "advance_type": "MONTH",  // MONTH, PERIOD, GENERAL
            "target_payment_period": "April 2023"
        }
        """
        sid = transaction.savepoint()

        try:
            # To'lov turini tekshirish
            payment_mode = request.query_params.get('payment_mode')
            if not payment_mode or payment_mode not in ['SALARY', 'ADVANCE']:
                return ApiResponse.error(
                    "URL parametrlarida to'lov turi (payment_mode=SALARY yoki payment_mode=ADVANCE) ko'rsatilishi kerak")

            # To'lov turga qarab kerakli yozuvni olish
            if payment_mode == 'SALARY':
                payment = get_object_or_404(SalaryPayment, pk=pk)
            else:  # payment_mode == 'ADVANCE'
                payment = get_object_or_404(EmployeeAdvance, pk=pk)

                # Avans ushlab qolingan bo'lsa, uni yangilab bo'lmaydi
                if payment.is_deducted:
                    return ApiResponse.error("Ushlab qolingan avans to'lovini yangilab bo'lmaydi")

            # Umumiy maydonlarni olish
            amount = request.data.get('amount')
            order_model_id = request.data.get('order_model_id')
            description = request.data.get('description')

            # Expense yozuvini olish
            expense = payment.expense
            updated_by = request.user.employee

            # Agar summa yangilanayotgan bo'lsa
            if amount is not None:
                # Summani float formatiga o'tkazish
                try:
                    amount = float(amount)
                except (ValueError, TypeError):
                    return ApiResponse.error("Noto'g'ri summa formati")

                # Income manbasi valyutasini tekshirish va yetarli mablag' borligini tekshirish
                income = expense.income_source
                if income.remaining_amount + expense.amount < amount:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(
                        f"Income manbasida yetarli {income.currency} yo'q: Mavjud {income.remaining_amount + expense.amount}, Kerak {amount}"
                    )

                # To'lov va expense yozuvlaridagi summani yangilash
                old_amount = payment.amount
                payment.amount = amount
                expense.amount = amount
                expense.uzs_equivalent = amount if expense.currency == 'UZS' else amount * expense.exchange_rate

                # OrderModelSalaryPayment'ni yangilash (agar mavjud bo'lsa)
                order_payment = OrderModelSalaryPayment.objects.filter(expense=expense).first()
                if order_payment:
                    order_payment.amount = amount
                    order_payment.save()

            # Agar order model yangilanayotgan bo'lsa
            if order_model_id and str(order_model_id) != str(getattr(payment.order_model, 'id', None)):
                # Yangi order modelni tekshirish
                try:
                    new_order_model, model_balance = self._check_order_model(
                        order_model_id, amount if amount is not None else payment.amount
                    )
                except ValueError as e:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(str(e))

                # Eski order modelni saqlash
                old_order_model = payment.order_model

                # To'lov va expense yozuvlaridagi order modelni yangilash
                payment.order_model = new_order_model
                expense.order_model = new_order_model

                # OrderModelSalaryPayment'ni yangilash
                order_payment = OrderModelSalaryPayment.objects.filter(expense=expense).first()
                if order_payment:
                    order_payment.order_model = new_order_model
                    order_payment.save()
                elif new_order_model:
                    # Agar mavjud bo'lmasa, yangi yozuv yaratish
                    payment_type = 'ADVANCE' if payment_mode == 'ADVANCE' else payment.payment_type
                    OrderModelSalaryPayment.objects.create(
                        order_model=new_order_model,
                        payment_type=payment_type,
                        amount=payment.amount,
                        payment_date=timezone.now().date(),
                        expense=expense,
                        employee=payment.employee,
                        description=payment.description,
                        created_by=updated_by
                    )

                # Eski va yangi order model balanslarini yangilash
                if old_order_model:
                    old_balance = OrderModelBalance.objects.filter(order_model=old_order_model).first()
                    if old_balance:
                        old_balance.update_balance()

                if model_balance:
                    model_balance.update_balance()

            # Izohni yangilash (agar berilgan bo'lsa)
            if description:
                payment.description = description
                expense.description = description

            # To'lov turiga qarab qo'shimcha maydonlarni yangilash
            if payment_mode == 'SALARY':
                # Oylik to'lovi uchun maxsus maydonlar
                payment_type = request.data.get('payment_type')
                period_type = request.data.get('period_type')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')
                month = request.data.get('month')
                year = request.data.get('year')

                # Oylik to'lovi maydonlarini yangilash
                if payment_type:
                    payment.payment_type = payment_type
                    expense.expense_type = 'SALARY' if payment_type == 'SALARY' else 'BONUS'

                if period_type:
                    payment.period_type = period_type

                if period_start:
                    payment.period_start = period_start

                if period_end:
                    payment.period_end = period_end

                if month is not None:
                    payment.month = month

                if year is not None:
                    payment.year = year

            else:  # payment_mode == 'ADVANCE'
                # Avans uchun maxsus maydonlar
                advance_type = request.data.get('advance_type')
                target_payment_period = request.data.get('target_payment_period')
                month = request.data.get('month')
                year = request.data.get('year')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')

                # Avans maydonlarini yangilash
                if advance_type:
                    payment.advance_type = advance_type

                if target_payment_period:
                    payment.target_payment_period = target_payment_period

                # Avans turiga qarab maydonlarni yangilash
                if advance_type == 'MONTH' or (payment.advance_type == 'MONTH' and not advance_type):
                    if month is not None:
                        payment.month = month
                    if year is not None:
                        payment.year = year
                    # MONTH turga o'zgarganda davr maydonlarini tozalash
                    if advance_type == 'MONTH' and payment.advance_type != 'MONTH':
                        payment.period_start = None
                        payment.period_end = None

                if advance_type == 'PERIOD' or (payment.advance_type == 'PERIOD' and not advance_type):
                    if period_start:
                        payment.period_start = period_start
                    if period_end:
                        payment.period_end = period_end
                    # PERIOD turga o'zgarganda oy/yil maydonlarini tozalash
                    if advance_type == 'PERIOD' and payment.advance_type != 'PERIOD':
                        payment.month = None
                        payment.year = None

                # GENERAL turga o'zgarganda barcha sana maydonlarini tozalash
                if advance_type == 'GENERAL' and payment.advance_type != 'GENERAL':
                    payment.month = None
                    payment.year = None
                    payment.period_start = None
                    payment.period_end = None

            # O'zgarishlarni saqlash
            expense.save()
            payment.save()

            # Xodim balansini yangilash
            employee_balance = EmployeeBalance.objects.get(employee=payment.employee)
            employee_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash
            expense.income_source.update_remaining_amount()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            # To'lov turiga qarab javob tayyorlash
            if payment_mode == 'SALARY':
                result = SalaryPaymentSerializer(payment).data
                message = "Oylik to'lovi muvaffaqiyatli yangilandi"
            else:
                result = EmployeeAdvanceSerializer(payment).data
                message = "Avans to'lovi muvaffaqiyatli yangilandi"

            return ApiResponse.success(message, result)

        except Exception as e:
            # Xato yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"To'lovni yangilashda xatolik: {str(e)}")


class BulkEmployeePaymentView(APIView):
    """
    Bir nechta xodimlarga bir vaqtda to'lov (oylik yoki avans) qilish API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def _check_order_model(self, order_model_id, total_amount):
        """
        OrderModel mavjudligini va yetarli balansga ega ekanligini tekshirish
        """
        if not order_model_id:
            return None, None

        order_model = get_object_or_404(OrderModels, id=order_model_id)

        # OrderModel balansini tekshirish va yaratish
        model_balance, created = OrderModelBalance.objects.get_or_create(
            order_model=order_model,
            defaults={
                'initial_budget': order_model.rasxod * order_model.order.quantity,
                'remaining_balance': order_model.rasxod * order_model.order.quantity
            }
        )

        # OrderModel balansida yetarli mablag' borligini tekshirish
        if model_balance.remaining_balance < total_amount:
            raise ValueError(
                f"OrderModel balansida yetarli mablag' yo'q: Mavjud {model_balance.remaining_balance}, Kerak {total_amount}"
            )

        return order_model, model_balance

    @transaction.atomic
    def post(self, request):
        """
        Bir nechta xodimlarga to'lov yaratish (oylik yoki avans)

        Request Body:
        {
            "payment_mode": "SALARY",  // SALARY yoki ADVANCE - to'lov turini belgilaydi
            "employees": [
                {
                    "employee_id": 123,  // Xodim ID
                    "amount": 1500000    // Xodimga to'lanadigan summa
                },
                {
                    "employee_id": 124,
                    "amount": 2000000
                },
                ...
            ],

            // Oylik to'lovlari uchun
            "payment_type": "SALARY",  // SALARY, BONUS
            "period_type": "MONTHLY",  // MONTHLY, WEEKLY, DAILY, CUSTOM
            "period_start": "2023-01-01",  // ixtiyoriy
            "period_end": "2023-01-31",    // ixtiyoriy
            "month": 1,                    // oy raqami
            "year": 2023,                  // yil

            // Avans to'lovlari uchun
            "advance_type": "MONTH",  // MONTH, PERIOD, GENERAL
            "target_payment_period": "April 2023",  // Avans qaysi oylik to'lovidan ushlab qolinadi

            // Umumiy maydonlar
            "order_model_id": 45,     // Ixtiyoriy - to'lov model hisobidan amalga oshirilsa
            "income_id": 78,          // Majburiy - To'lov manbasi
            "description": "Yanvar 2023 uchun oylik maosh"
        }
        """
        # Tranzaksiyani boshlash uchun saqlash nuqtasini yaratamiz
        sid = transaction.savepoint()

        try:
            # Umumiy ma'lumotlarni olish
            payment_mode = request.data.get('payment_mode')
            if not payment_mode or payment_mode not in ['SALARY', 'ADVANCE']:
                return ApiResponse.error("To'lov turi (SALARY yoki ADVANCE) ko'rsatilishi kerak")

            employees_data = request.data.get('employees', [])
            if not employees_data or not isinstance(employees_data, list):
                return ApiResponse.error("To'lov qilinadigan xodimlar ro'yxati ko'rsatilishi kerak")

            order_model_id = request.data.get('order_model_id')
            income_id = request.data.get('income_id')
            description = request.data.get('description', '')

            # Majburiy maydonlarni tekshirish
            if not income_id:
                return ApiResponse.error("To'lov manbasi (income_id) ko'rsatilishi kerak")

            # Barcha summalarni hisoblaymiz
            total_amount = 0
            for employee_data in employees_data:
                try:
                    amount = float(employee_data.get('amount', 0))
                    if amount <= 0:
                        return ApiResponse.error(
                            f"Xodim ID {employee_data.get('employee_id')} uchun noto'g'ri summa: {amount}")
                    total_amount += amount
                except (ValueError, TypeError):
                    return ApiResponse.error(
                        f"Xodim ID {employee_data.get('employee_id')} uchun noto'g'ri summa formati")

            # Income manbasi va OrderModel tekshirish
            income = get_object_or_404(Income, id=income_id)
            created_by = request.user.employee

            # OrderModel tekshirish va balansini olish (agar berilgan bo'lsa)
            if not order_model_id:
                return ApiResponse.error('Order model majburiy')

            if order_model_id:
                try:
                    order_model, model_balance = self._check_order_model(order_model_id, total_amount)
                except ValueError as e:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(str(e))
            else:
                order_model, model_balance = None, None

            # Income manbasi valyutasini va yetarli mablag' borligini tekshirish
            if income.remaining_amount < total_amount:
                transaction.savepoint_rollback(sid)
                return ApiResponse.error(
                    f"Income manbasida yetarli {income.currency} yo'q: Mavjud {income.remaining_amount}, Kerak {total_amount}"
                )

            # To'lov turiga qarab maxsus maydonlarni olish
            if payment_mode == 'SALARY':
                payment_type = request.data.get('payment_type', 'SALARY')
                period_type = request.data.get('period_type', 'MONTHLY')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')
                month = request.data.get('month')
                year = request.data.get('year')
            else:  # payment_mode == 'ADVANCE'
                advance_type = request.data.get('advance_type', 'GENERAL')
                target_payment_period = request.data.get('target_payment_period', '')
                month = request.data.get('month')
                year = request.data.get('year')
                period_start = request.data.get('period_start')
                period_end = request.data.get('period_end')

                # Avans turi bo'yicha maydonlarni tekshirish
                if advance_type == 'MONTH' and (not month or not year):
                    return ApiResponse.error("'MONTH' avans turi uchun oy va yil ko'rsatilishi shart")

                if advance_type == 'PERIOD' and (not period_start or not period_end):
                    return ApiResponse.error("'PERIOD' avans turi uchun davr boshi va oxiri ko'rsatilishi shart")

            # Har bir xodim uchun to'lov yaratamiz
            results = []
            for employee_data in employees_data:
                employee_id = employee_data.get('employee_id')
                amount = float(employee_data.get('amount', 0))

                # Xodimni tekshirish
                try:
                    employee = get_object_or_404(Employees, id=employee_id)
                except Exception as e:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(f"Xodim ID {employee_id} topilmadi: {str(e)}")

                # To'lov turiga qarab har xil amallarni bajarish
                if payment_mode == 'SALARY':
                    # Expense (xarajat) yozuvini yaratish
                    expense = Expense.objects.create(
                        expense_type='SALARY' if payment_type == 'SALARY' else 'BONUS',
                        amount=amount,
                        currency=income.currency,  # Income valyutasidan olish
                        uzs_equivalent=amount if income.currency == 'UZS' else amount * income.exchange_rate,
                        exchange_rate=income.exchange_rate if income.currency == 'USD' else None,
                        branch=employee.branch,
                        income_source=income,
                        order_model=order_model,
                        recipient_employee=employee,
                        expense_date=period_end or period_start or timezone.now().date(),
                        description=description,
                        created_by=created_by
                    )

                    # Oylik to'lovi yozuvini yaratish
                    payment = SalaryPayment.objects.create(
                        employee=employee,
                        payment_type=payment_type,
                        amount=amount,
                        period_type=period_type,
                        period_start=period_start,
                        period_end=period_end,
                        month=month,
                        year=year,
                        expense=expense,
                        order_model=order_model,
                        payment_date=timezone.now(),
                        description=description,
                        created_by=created_by
                    )

                    # Avanslarni tekshirish va ushlab qolish
                    active_advances = EmployeeAdvance.objects.filter(
                        employee=employee,
                        is_deducted=False
                    )

                    # Ushlab qolish kerak bo'lgan avanslar
                    for advance in active_advances:
                        # Agar avans konkret oyga belgilangan bo'lsa
                        if (advance.target_payment_period and
                                (month and year) and
                                advance.target_payment_period == f"{month}/{year}"):
                            # Avansni ushlab qolingan deb belgilash
                            advance.is_deducted = True
                            advance.save()

                    # OrderModelSalaryPayment yaratish (agar order_model mavjud bo'lsa)
                    if order_model:
                        OrderModelSalaryPayment.objects.create(
                            order_model=order_model,
                            payment_type=payment_type,
                            amount=amount,
                            payment_date=timezone.now().date(),
                            expense=expense,
                            employee=employee,
                            description=description,
                            created_by=created_by
                        )

                    # Javob uchun ma'lumotlarni tayyorlash
                    result = SalaryPaymentSerializer(payment).data

                else:  # payment_mode == 'ADVANCE'
                    # Expense (xarajat) yozuvini yaratish
                    expense = Expense.objects.create(
                        expense_type='ADVANCE',
                        amount=amount,
                        currency=income.currency,  # Income valyutasidan olish
                        uzs_equivalent=amount if income.currency == 'UZS' else amount * income.exchange_rate,
                        exchange_rate=income.exchange_rate if income.currency == 'USD' else None,
                        branch=employee.branch,
                        income_source=income,
                        order_model=order_model,
                        recipient_employee=employee,
                        expense_date=timezone.now().date(),
                        description=description,
                        created_by=created_by
                    )

                    # Avans yozuvini yaratish
                    advance = EmployeeAdvance.objects.create(
                        employee=employee,
                        amount=amount,
                        advance_type=advance_type,
                        month=month if advance_type == 'MONTH' else None,
                        year=year if advance_type == 'MONTH' else None,
                        period_start=period_start if advance_type == 'PERIOD' else None,
                        period_end=period_end if advance_type == 'PERIOD' else None,
                        expense=expense,
                        order_model=order_model,
                        advance_date=timezone.now(),
                        description=description,
                        is_deducted=False,
                        created_by=created_by,
                        target_payment_period=target_payment_period
                    )

                    # OrderModelSalaryPayment yaratish (agar order_model mavjud bo'lsa)
                    if order_model:
                        OrderModelSalaryPayment.objects.create(
                            order_model=order_model,
                            payment_type='ADVANCE',
                            amount=amount,
                            payment_date=timezone.now().date(),
                            expense=expense,
                            employee=employee,
                            description=description,
                            created_by=created_by
                        )

                    # Javob uchun ma'lumotlarni tayyorlash
                    result = EmployeeAdvanceSerializer(advance).data

                # Xodim balansini yangilash
                employee_balance, created = EmployeeBalance.objects.get_or_create(
                    employee=employee,
                    defaults={
                        'total_earned': 0,
                        'total_paid': 0,
                        'current_balance': 0
                    }
                )
                employee_balance.update_balance()

                results.append({
                    "employee_id": employee_id,
                    "employee_name": employee.name,
                    "amount": amount,
                    "result": result
                })

            # OrderModel balansini yangilash (agar mavjud bo'lsa)
            if order_model and model_balance:
                model_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash
            income.update_remaining_amount()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            message = f"{len(results)} ta xodimga {'oylik' if payment_mode == 'SALARY' else 'avans'} to'lovi muvaffaqiyatli yaratildi"
            return ApiResponse.success(message, results)

        except Exception as e:
            # Xato yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"To'lovni yaratishda xatolik: {str(e)}")


class EmployeeBalanceListView(APIView):
    """
    Employee balance information API
    Shows total earned money, total paid money, and current balance for each employee
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Get employee balance information with optional filtering

        Query parameters:
        - employee_id: Filter by specific employee
        - department_id: Filter by department
        - group_id: Filter by group
        - branch_id: Filter by branch
        - status: Filter by employee status
        - debt_only: Set to 'true' to show only employees with debt
        - search: Search by employee name or phone
        - sort_by: Sort field (total_earned, total_paid, current_balance, etc.)
        - sort_dir: Sort direction (asc or desc)
        """

        # Start with all balances and apply filters
        queryset = EmployeeBalance.objects.select_related(
            'employee',
            'employee__department',
            'employee__group'
        ).all()

        # Apply filters
        employee_id = request.query_params.get('employee_id')
        department_id = request.query_params.get('department_id')
        group_id = request.query_params.get('group_id')
        branch_id = request.query_params.get('branch_id')
        status = request.query_params.get('status')
        debt_only = request.query_params.get('debt_only', '').lower() == 'true'
        search = request.query_params.get('search', '')

        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)

        if department_id:
            queryset = queryset.filter(employee__department_id=department_id)

        if group_id:
            queryset = queryset.filter(employee__group_id=group_id)

        if branch_id:
            queryset = queryset.filter(employee__branch_id=branch_id)

        if status:
            queryset = queryset.filter(employee__status=status)

        if debt_only:
            queryset = queryset.filter(current_balance__lt=0)

        if search:
            queryset = queryset.filter(
                Q(employee__name__icontains=search) |
                Q(employee__phone__icontains=search)
            )

        # Apply sorting
        sort_by = request.query_params.get('sort_by', 'last_updated')
        sort_dir = request.query_params.get('sort_dir', 'desc')

        valid_sort_fields = [
            'total_earned', 'total_paid', 'current_balance',
            'last_updated', 'employee__name'
        ]

        if sort_by not in valid_sort_fields:
            sort_by = 'last_updated'

        if sort_dir == 'asc':
            sort_field = sort_by
        else:
            sort_field = f'-{sort_by}'

        queryset = queryset.order_by(sort_field)

        # Apply pagination
        paginated_queryset = queryset

        # Get detailed balance information for each employee
        results = []
        for balance in paginated_queryset:
            employee = balance.employee

            # Get total salary earned
            total_salary_earned = Salary.objects.filter(
                employee=employee
            ).aggregate(total=Sum('amount'))['total'] or 0

            # Get total salary paid (excluding advances)
            total_salary_paid = SalaryPayment.objects.filter(
                employee=employee,
                payment_type='SALARY'
            ).aggregate(total=Sum('amount'))['total'] or 0

            # Get total advances
            total_advances = EmployeeAdvance.objects.filter(
                employee=employee
            ).aggregate(total=Sum('amount'))['total'] or 0

            # Calculate current debt (negative balance means company owes the employee)
            current_debt = max(0, float(total_salary_earned) - float(total_salary_paid) - float(total_advances))

            # Create serializer with additional data
            serializer_data = {
                'employee': balance.employee,
                'total_earned': balance.total_earned,
                'total_paid': balance.total_paid,
                'current_balance': balance.current_balance,
                'last_updated': balance.last_updated,
                'total_salary_earned': total_salary_earned,
                'total_salary_paid': total_salary_paid,
                'total_advances': total_advances,
                'current_debt': current_debt
            }

            serializer = EmployeeBalanceSerializer(balance, context={'request': request})
            result_data = serializer.data

            # Add additional calculated fields
            result_data['total_salary_earned'] = total_salary_earned
            result_data['total_salary_paid'] = total_salary_paid
            result_data['total_advances'] = total_advances
            result_data['current_debt'] = current_debt

            results.append(result_data)

        # Return paginated response
        return Response({

            'results': results
        })


class EmployeeBalanceDetailView(APIView):
    """
    Detailed balance information for a specific employee
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, employee_id):
        """
        Get detailed balance information for a specific employee

        Path parameters:
        - employee_id: Employee ID to get details for
        """
        # Get employee and check if exists
        employee = get_object_or_404(Employees, id=employee_id)

        # Get or create employee balance
        balance, created = EmployeeBalance.objects.get_or_create(
            employee=employee,
            defaults={
                'total_earned': 0,
                'total_paid': 0,
                'current_balance': 0
            }
        )

        # If balance was just created or needs updating, update it
        if created or request.query_params.get('refresh', '').lower() == 'true':
            balance.update_balance()
            balance.refresh_from_db()

        # Get detailed financial information
        # Total salary earned
        total_salary_earned = Salary.objects.filter(
            employee=employee
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Total salary paid (excluding advances)
        total_salary_paid = SalaryPayment.objects.filter(
            employee=employee,
            payment_type='SALARY'
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Total advances
        total_advances = EmployeeAdvance.objects.filter(
            employee=employee
        ).aggregate(total=Sum('amount'))['total'] or 0

        # Get recent payments (salary and advances)
        recent_salary_payments = SalaryPayment.objects.filter(
            employee=employee
        ).order_by('-payment_date')[:5]

        recent_advances = EmployeeAdvance.objects.filter(
            employee=employee
        ).order_by('-advance_date')[:5]

        # Calculate current debt (negative balance means company owes the employee)
        current_debt = max(0, float(total_salary_earned) - float(total_salary_paid) - float(total_advances))

        # Prepare response data
        response_data = {
            'employee': {
                'id': employee.id,
                'name': employee.name,
                'phone': employee.phone,
                'department': employee.department.name if employee.department else None,
                'group': employee.group.name if employee.group else None,
                'status': employee.status,
                'type': employee.type,
                'payment_type': employee.payment_type
            },
            'balance': {
                'total_earned': balance.total_earned,
                'total_paid': balance.total_paid,
                'current_balance': balance.current_balance,
                'total_salary_earned': total_salary_earned,
                'total_salary_paid': total_salary_paid,
                'total_advances': total_advances,
                'current_debt': current_debt,
                'last_updated': balance.last_updated
            },
            'recent_payments': [
                {
                    'id': payment.id,
                    'type': payment.payment_type,
                    'amount': payment.amount,
                    'date': payment.payment_date,
                    'description': payment.description
                }
                for payment in recent_salary_payments
            ],
            'recent_advances': [
                {
                    'id': advance.id,
                    'amount': advance.amount,
                    'date': advance.advance_date,
                    'is_deducted': advance.is_deducted,
                    'description': advance.description
                }
                for advance in recent_advances
            ]
        }

        return ApiResponse.success('Employee balance details retrieved successfully', response_data)


class DepartmentBalanceSummaryView(APIView):
    """
    Summary of balances grouped by department
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Get summary of employee balances grouped by department
        """
        # Get all departments
        departments = Departament.objects.all()

        results = []
        for department in departments:
            # Get all employees in department
            employees = Employees.objects.filter(department=department)

            # Get balances for these employees
            balances = EmployeeBalance.objects.filter(employee__in=employees)

            # Calculate totals
            total_earned = balances.aggregate(total=Sum('total_earned'))['total'] or 0
            total_paid = balances.aggregate(total=Sum('total_paid'))['total'] or 0
            current_balance = balances.aggregate(total=Sum('current_balance'))['total'] or 0

            # Calculate additional stats
            employee_count = employees.count()

            # Get debt information
            debt_count = balances.filter(current_balance__lt=0).count()
            total_debt = abs(balances.filter(current_balance__lt=0).aggregate(
                total=Sum('current_balance')
            )['total'] or 0)

            results.append({
                'department': {
                    'id': department.id,
                    'name': department.name,
                    'branch': department.branch.name if department.branch else None
                },
                'summary': {
                    'employee_count': employee_count,
                    'total_earned': total_earned,
                    'total_paid': total_paid,
                    'current_balance': current_balance,
                    'debt_count': debt_count,
                    'total_debt': total_debt
                }
            })

        return ApiResponse.success('Department balance summary retrieved successfully', results)


class OrderModelBalanceDetailView(APIView):
    """
    Buyurtma model balansi bo'yicha batafsil ma'lumotlar
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, model_id):
        """
        Buyurtma model balansi haqida ma'lumot olish

        Path parameters:
        - model_id: Buyurtma model ID raqami

        Query parameters:
        - refresh: Balansni qayta hisoblash uchun 'true' qiymatini bering
        """
        try:
            # Buyurtma modelni olish
            order_model = get_object_or_404(OrderModels, id=model_id)

            # Balans yozuvini olish yoki yaratish
            try:
                initial_budget = float(order_model.rasxod) * float(order_model.order.quantity)
                balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=order_model,
                    defaults={
                        'initial_budget': initial_budget,
                        'remaining_balance': initial_budget
                    }
                )
            except:
                # Agar order.quantity kabi qiymatlar olishda xatolik bo'lsa
                balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=order_model,
                    defaults={
                        'initial_budget': 0,
                        'remaining_balance': 0
                    }
                )

            # Agar yangi yaratilgan bo'lsa yoki refresh so'ralgan bo'lsa, balansni yangilash
            if created or request.query_params.get('refresh', '').lower() == 'true':
                balance.update_balance()
                balance.refresh_from_db()

            # Barcha xarajatlarni olish
            expenses = OrderModelSalaryPayment.objects.filter(
                order_model=order_model
            ).select_related('employee', 'expense').order_by('-payment_date')

            # STATISTIKALARNI HISOBLASH

            # 1. UMUMIY BALANS MA'LUMOTLARI
            budget = float(balance.initial_budget)
            remaining = float(balance.remaining_balance)
            used = budget - remaining
            used_percent = 0
            if budget > 0:
                used_percent = round(used / budget * 100, 1)

            # 2. MODEL VA BUYURTMA MA'LUMOTLARI
            model_name = "Nomsiz model"
            if hasattr(order_model, 'model') and order_model.model:
                model_name = order_model.model.name

            order_name = "Nomsiz buyurtma"
            if hasattr(order_model, 'order') and order_model.order:
                order_name = order_model.order.name

            quantity = 0
            if hasattr(order_model, 'order') and order_model.order:
                quantity = order_model.order.quantity

            # 3. UMUMIY XARAJAT STATISTIKASI
            total_expenses_count = expenses.count()
            total_expenses_amount = 0
            expenses_sum_result = expenses.aggregate(total=Sum('amount'))
            if expenses_sum_result['total'] is not None:
                total_expenses_amount = float(expenses_sum_result['total'])

            # 4. TO'LOV TURLARI BO'YICHA STATISTIKA
            payment_type_stats = []
            payment_types_result = expenses.values('payment_type').annotate(
                count=Count('id'),
                total=Sum('amount')
            )

            for payment_type in payment_types_result:
                payment_type_stats.append({
                    'type': payment_type['payment_type'],
                    'count': payment_type['count'],
                    'total': float(payment_type['total']) if payment_type['total'] is not None else 0
                })

            # 5. DEPARTAMENTLAR BO'YICHA STATISTIKA
            department_stats = []
            total_for_percent = total_expenses_amount if total_expenses_amount > 0 else 1

            dept_results = expenses.values(
                'employee__department__id',
                'employee__department__name'
            ).annotate(
                count=Count('id'),
                total=Sum('amount')
            ).order_by('-total')

            for dept in dept_results:
                dept_total = float(dept['total']) if dept['total'] is not None else 0
                dept_percent = round(dept_total / total_for_percent * 100, 1)

                department_stats.append({
                    'id': dept['employee__department__id'],
                    'name': dept['employee__department__name'] or 'Departamentsiz',
                    'count': dept['count'],
                    'total': dept_total,
                    'percent': dept_percent
                })

            # 6. GURUHLAR BO'YICHA STATISTIKA
            group_stats = []

            group_results = expenses.values(
                'employee__group__id',
                'employee__group__name'
            ).annotate(
                count=Count('id'),
                total=Sum('amount')
            ).order_by('-total')

            for group in group_results:
                group_total = float(group['total']) if group['total'] is not None else 0
                group_percent = round(group_total / total_for_percent * 100, 1)

                group_stats.append({
                    'id': group['employee__group__id'],
                    'name': group['employee__group__name'] or 'Guruhsiz',
                    'count': group['count'],
                    'total': group_total,
                    'percent': group_percent
                })

            # 7. XODIMLAR BO'YICHA STATISTIKA
            employee_stats = []

            employee_results = expenses.values(
                'employee__id',
                'employee__name'
            ).annotate(
                count=Count('id'),
                total=Sum('amount')
            ).order_by('-total')[:10]  # Top 10 xodim

            for emp in employee_results:
                emp_total = float(emp['total']) if emp['total'] is not None else 0
                emp_percent = round(emp_total / total_for_percent * 100, 1)

                employee_stats.append({
                    'id': emp['employee__id'],
                    'name': emp['employee__name'],
                    'count': emp['count'],
                    'total': emp_total,
                    'percent': emp_percent
                })

            # 8. OYLIK XARAJATLAR TRENDI
            monthly_stats = []

            monthly_results = expenses.annotate(
                month=TruncMonth('payment_date')
            ).values('month').annotate(
                count=Count('id'),
                total=Sum('amount')
            ).order_by('month')

            for month_data in monthly_results:
                monthly_stats.append({
                    'month': month_data['month'].strftime('%Y-%m'),
                    'count': month_data['count'],
                    'total': float(month_data['total']) if month_data['total'] is not None else 0
                })

            # 9. OXIRGI XARAJATLAR
            all_expenses = []
            for expense in expenses:  # Oxirgi 10 ta xarajat
                all_expenses.append({
                    'id': expense.id,
                    'type': expense.payment_type,
                    'amount': float(expense.amount),
                    'date': expense.payment_date,
                    'employee': expense.employee.name,
                    'description': expense.description
                })

            # NATIJANI TAYYORLASH
            response_data = {
                'order_model': {
                    'id': order_model.id,
                    'name': model_name,
                    'order_name': order_name,
                    'quantity': quantity,
                    'rasxod': float(order_model.rasxod)
                },
                'balance': {
                    'budget': budget,
                    'remaining': remaining,
                    'used': used,
                    'used_percent': used_percent,
                    'last_updated': balance.last_updated
                },
                'summary': {
                    'total_expenses': total_expenses_count,
                    'total_amount': total_expenses_amount,
                    'payment_types': payment_type_stats
                },
                'departments': department_stats,
                'groups': group_stats,
                'employees': employee_stats,
                'monthly_trend': monthly_stats,
                'recent_expenses': all_expenses
            }

            return ApiResponse.success('Buyurtma model balansi ma\'lumotlari olindi', response_data)

        except Exception as e:
            return ApiResponse.error(str(e))


class OrderModelSummaryView(APIView):
    """
    Buyurtma modellari umumiy statistikasi
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Buyurtma modellari umumiy statistikasini olish

        Query parameters:
        - refresh: Barcha balanslarni yangilash uchun 'true' qiymati
        """
        try:
            # Refresh parametrini tekshirish
            # refresh = request.query_params.get('refresh', '').lower() == 'true'

            # Filial bo'yicha filtrlash
            branch_id = request.branch_id

            # Balans yaratish yoki mavjudlarini yangilash
            self.create_or_update_balances(branch_id)

            # Filial bo'yicha balanslarni olish
            queryset = OrderModelBalance.objects.filter(
                order_model__order__branch_id=branch_id
            ).all()

            # Umumiy statistika
            total_models = queryset.count()
            total_budget = queryset.aggregate(total=Sum('initial_budget'))['total'] or 0
            total_remaining = queryset.aggregate(total=Sum('remaining_balance'))['total'] or 0
            total_used = total_budget - total_remaining

            # Overall percentage
            overall_percent = 0
            if total_budget > 0:
                overall_percent = round(float(total_used / total_budget * 100), 1)

            # Natijani tayyorlash
            response_data = {
                'total_models': total_models,
                'total_budget': float(total_budget),
                'total_used': float(total_used),
                'total_remaining': float(total_remaining),
                'overall_percent': overall_percent
            }

            return ApiResponse.success('Umumiy statistika', response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def create_or_update_balances(self, branch_id=None):
        """
        Barcha OrderModel lar uchun OrderModelBalance yaratish yoki yangilash
        """
        # OrderModel larni olish
        order_models = OrderModels.objects.all()

        # Filial bo'yicha filtrlash
        if branch_id:
            order_models = order_models.filter(order__branch_id=branch_id)

        # Har bir model uchun balans yaratish yoki yangilash
        for order_model in order_models:
            try:
                # Modelda buyurtma va rasxod borligini tekshirish
                if not hasattr(order_model, 'order') or not order_model.order:
                    continue

                # Balansni olish yoki yaratish
                initial_budget = float(order_model.rasxod * order_model.order.quantity)

                balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=order_model,
                    defaults={
                        'initial_budget': initial_budget,
                        'remaining_balance': initial_budget
                    }
                )

                # Balansni yangilash
                balance.update_balance()

            except Exception as e:
                # Xatolik yuz bersa, keyingi modelga o'tish
                print(f"Error updating balance for model {order_model.id}: {str(e)}")
                continue


class OrderModelBalanceListView(APIView):
    """
    Buyurtma modellari balanslari ro'yxati
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Buyurtma modellari balanslari ro'yxatini olish

        Query parameters:
        - order_id: Buyurtma ID bo'yicha filtrlash
        - refresh: Balanslarni yangilash uchun 'true' qiymati
        """
        try:
            # Refresh parametrini tekshirish

            # Agar refresh so'ralgan bo'lsa, barcha modellar uchun balanslarni tekshirish
            branch_id = request.branch_id
            self.create_or_update_balances(branch_id)

            # OrderModelBalance ma'lumotlarini olish
            balances = OrderModelBalance.objects.filter(
                order_model__order__branch_id=branch_id
            ).all()
            # Buyurtma ID bo'yicha filtrlash
            order_id = request.query_params.get('order_id')
            if order_id:
                balances = balances.filter(order_model__order_id=order_id)

            # Eng ko'p foydalanilgan balanslar bo'yicha saralash
            balances = balances.order_by('-initial_budget', 'remaining_balance')

            # Natijani tayyorlash
            result = []
            for balance in balances:
                # Ma'lumotlarni xavfsiz olish
                model_name = "Nomsiz model"
                if hasattr(balance.order_model, 'model') and balance.order_model.model:
                    model_name = balance.order_model.model.name

                order_name = "Nomsiz buyurtma"
                if hasattr(balance.order_model, 'order') and balance.order_model.order:
                    order_name = balance.order_model.order.name

                # Foizni hisoblash
                budget = float(balance.initial_budget)
                remaining = float(balance.remaining_balance)
                used = budget - remaining
                used_percent = 0
                if budget > 0:
                    used_percent = round(used / budget * 100, 1)

                # Natija
                result.append({
                    'id': balance.order_model_id,
                    'model_name': model_name,
                    'model_id': balance.order_model_id,
                    'order_name': order_name,
                    'order_id': balance.order_model.order_id,
                    'quantity': balance.order_model.order.quantity,
                    'budget': budget,
                    'remaining': remaining,
                    'used': used,
                    'used_percent': used_percent
                })

            return ApiResponse.success('Balanslar ro\'yxati olindi', result)

        except Exception as e:
            return ApiResponse.error(str(e))

    def create_or_update_balances(self, branch_id=None):
        """
        Barcha OrderModel lar uchun OrderModelBalance yaratish yoki yangilash
        """
        # OrderModel larni olish
        order_models = OrderModels.objects.all()

        # Filial bo'yicha filtrlash
        if branch_id:
            order_models = order_models.filter(order__branch_id=branch_id)

        # Har bir model uchun balans yaratish yoki yangilash
        for order_model in order_models:
            try:
                # Modelda buyurtma va rasxod borligini tekshirish
                if not hasattr(order_model, 'order') or not order_model.order:
                    continue

                # Balansni olish yoki yaratish
                initial_budget = float(order_model.rasxod * order_model.order.quantity)

                balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=order_model,
                    defaults={
                        'initial_budget': initial_budget,
                        'remaining_balance': initial_budget
                    }
                )

                # Balansni yangilash
                balance.update_balance()

            except Exception as e:
                # Xatolik yuz bersa, keyingi modelga o'tish
                print(f"Error updating balance for model {order_model.id}: {str(e)}")
                continue
