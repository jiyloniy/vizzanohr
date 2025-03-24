from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q, DecimalField
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth, Coalesce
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
from employer.models.salary import EmployeeBalance, Salary, SalaryPayment, EmployeeAdvance, EmployeeLoan
from employer.models.salary import Income
from employer.models.salary import OrderModelBalance, OrderModelSalaryPayment, Expense
from user.models import User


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
    Enhanced Employee balance information API
    Shows total earned money, total paid money, current balance, monthly payments,
    and loan information for each employee
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Get employee balance information with optional filtering

        Query parameters:

        Organization filters:
            - employee_id:    Bitta aniq hodimni ID bo'yicha filterlash
            - department_id:  Bo'lim bo'yicha filterlash
            - group_id:       Guruh bo'yicha filterlash
            - branch_id:      Filial bo'yicha filterlash
            - status:         Hodim statusi bo'yicha filterlash

        Financial filters:
            - debt_only:      'true' qilinsa, faqat qarzi bor hodimlar ko'rsatiladi

        Search:
            - search:         Hodim ismi yoki telefon raqami bo'yicha qidirish

        Vaqt filterlari:
            - date_from:      Shu sanadan boshlab ma'lumotlarni ko'rsatish (format: YYYY-MM-DD)
            - date_to:        Shu sanagacha ma'lumotlarni ko'rsatish (format: YYYY-MM-DD)
            - month:          Oy bo'yicha filterlash (1-12)
            - year:           Yil bo'yicha filterlash (masalan: 2025)

        Saralash:
            - sort_by:        Saralash ustuni (total_earned, total_paid, current_balance,
                             current_month_salary, current_month_advance, total_loans, last_updated, employee__name)
            - sort_dir:       Saralash yo'nalishi (asc - o'sish tartibida, desc - kamayish tartibida)
        """
        branch_id = getattr(request, 'branch_id', None)

        # First ensure all employees in this branch have a balance record
        # and that each balance record is up-to-date
        employers = Employees.objects.filter(branch_id=branch_id).all()
        users = User.objects.all().values_list('id', flat=True)
        for employer in employers:
            balance, created = EmployeeBalance.objects.get_or_create(
                employee=employer,
                defaults={
                    'total_earned': 0,
                    'total_paid': 0,
                    'current_balance': 0
                }
            )
            # Update the balance
            balance.update_balance()
            balance.refresh_from_db()

        # Start with all employees and apply filters
        queryset = EmployeeBalance.objects.filter(employee__branch_id=branch_id).all()

        # Apply filters for employee and organization structure
        employee_id = request.query_params.get('employee_id')
        department_id = request.query_params.get('department_id')
        group_id = request.query_params.get('group_id')
        param_branch_id = request.query_params.get('branch_id')
        status = request.query_params.get('status')
        debt_only = request.query_params.get('debt_only', '').lower() == 'true'
        search = request.query_params.get('search', '')

        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)

        if department_id:
            queryset = queryset.filter(employee__department_id=department_id)

        if group_id:
            queryset = queryset.filter(employee__group_id=group_id)

        if param_branch_id:
            queryset = queryset.filter(employee__branch_id=param_branch_id)

        if status:
            queryset = queryset.filter(employee__status=status)

        if debt_only:
            queryset = queryset.filter(current_balance__lt=0)

        if search:
            queryset = queryset.filter(
                Q(employee__name__icontains=search) |
                Q(employee__phone__icontains=search)
            )

        # Get date filtering parameters
        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')
        month = request.query_params.get('month')
        year = request.query_params.get('year')

        # Prepare date filters for queries
        date_filters = {}
        payment_date_filters = {}

        # Process date range if provided
        if date_from:
            try:
                date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
                date_filters['date__gte'] = date_from_obj
                payment_date_filters['payment_date__date__gte'] = date_from_obj
            except ValueError:
                pass

        if date_to:
            try:
                date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
                date_filters['date__lte'] = date_to_obj
                payment_date_filters['payment_date__date__lte'] = date_to_obj
            except ValueError:
                pass

        # Process month and year if provided
        if month and month.isdigit() and 1 <= int(month) <= 12:
            month_int = int(month)
            date_filters['date__month'] = month_int
            payment_date_filters['payment_date__month'] = month_int

        if year and year.isdigit() and len(year) == 4:
            year_int = int(year)
            date_filters['date__year'] = year_int
            payment_date_filters['payment_date__year'] = year_int

        # Get the current month and year for filtering this month's data
        current_date = timezone.now().date()
        current_month = current_date.month
        current_year = current_date.year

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

        # Apply pagination if needed
        paginated_queryset = queryset

        # Get detailed balance information for each employee
        results = []
        for balance in paginated_queryset:
            employee = balance.employee

            # Get total salary earned (always get the complete total regardless of date filters)
            total_salary_earned = Salary.objects.filter(
                employee=employee
            ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get filtered salary earned if date filters are present
            filtered_salary_earned = total_salary_earned
            if date_filters:
                filtered_salary_earned = Salary.objects.filter(
                    employee=employee,
                    **date_filters
                ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get total salary paid (always get the complete total)
            total_salary_paid = SalaryPayment.objects.filter(
                employee=employee,
                payment_type='SALARY'
            ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get filtered salary paid if date filters are present
            filtered_salary_paid = total_salary_paid
            if payment_date_filters:
                filtered_salary_paid = SalaryPayment.objects.filter(
                    employee=employee,
                    payment_type='SALARY',
                    **payment_date_filters
                ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get this month's salary payments
            current_month_salary = SalaryPayment.objects.filter(
                employee=employee,
                payment_type='SALARY',
                payment_date__month=current_month,
                payment_date__year=current_year
            ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get total advances (always get the complete total)
            total_advances = SalaryPayment.objects.filter(
                employee=employee,
                payment_type='ADVANCE'
            ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get filtered advances if date filters are present
            filtered_advances = total_advances
            if payment_date_filters:
                filtered_advances = SalaryPayment.objects.filter(
                    employee=employee,
                    payment_type='ADVANCE',
                    **payment_date_filters
                ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get this month's advance payments
            current_month_advance = SalaryPayment.objects.filter(
                employee=employee,
                payment_type='ADVANCE',
                payment_date__month=current_month,
                payment_date__year=current_year
            ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']

            # Get employee loans information
            # Total loan amount for the employee (always get the complete total)
            total_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            ).aggregate(
                total=Coalesce(Sum('remaining_amount'), 0, output_field=DecimalField())
            )['total']

            # Calculate current debt (if salary earned > paid, company owes employee)
            current_debt = max(0, float(total_salary_earned) - float(total_salary_paid) - float(total_advances))

            # Create serializer with additional data
            serializer = EmployeeBalanceSerializer(balance, context={'request': request})
            result_data = serializer.data

            # Add additional calculated fields manually
            # Always show the complete total for current_balance
            result_data['current_balance'] = balance.current_balance

            # Total earned and paid money (regardless of date filter)
            result_data['total_earned'] = total_salary_earned
            result_data['total_paid'] = total_salary_paid + total_advances

            # Add fields from the old serializer that are now calculated manually
            result_data['total_salary_earned'] = total_salary_earned
            result_data['total_salary_paid'] = total_salary_paid
            result_data['total_advances'] = total_advances
            result_data['current_debt'] = current_debt

            # Filtered data if date filters are applied
            result_data['filtered_earned'] = filtered_salary_earned if date_filters else total_salary_earned
            result_data['filtered_paid'] = (
                filtered_salary_paid + filtered_advances if payment_date_filters
                else total_salary_paid + total_advances
            )

            # Current month information
            result_data['current_month_salary'] = current_month_salary
            result_data['current_month_advance'] = current_month_advance

            # Loan information
            result_data['total_loans'] = total_loans

            # Add employee information
            result_data['employee_name'] = employee.name
            result_data['employee_username'] = employee.user.username if employee.user_id in users else ''
            result_data['employee_phone'] = employee.phone
            result_data['employee_status'] = employee.status
            result_data['department'] = employee.department.name if employee.department else None
            result_data['department_id'] = employee.department.id if employee.department else None
            result_data['group'] = employee.group.name if employee.group else None
            result_data['group_id'] = employee.group.id if employee.group else None
            result_data['branch'] = employee.branch.name if employee.branch else None

            results.append(result_data)

        # Return response
        return Response({
            'results': results,
            'count': len(results),
            'filters_applied': bool(date_filters or payment_date_filters)
        })


import asyncio
import concurrent.futures
from datetime import datetime
from functools import partial

from django.db.models import Sum, Q, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.models.models import Employees
from user.models import User


# class EmployeeBalanceListView(APIView):
#     """
#     Enhanced and optimized Employee balance information API
#     Shows total earned money, total paid money, current balance, monthly payments,
#     and loan information for each employee
#     """
#     permission_classes = [OnlyCeo]
#     authentication_classes = [PHPJWTAuthentication]
#
#     def get(self, request):
#         # Get branch_id from request
#         branch_id = getattr(request, 'branch_id', None)
#
#         # Pre-create balance records for all employees (only if they don't exist)
#         self._ensure_balance_records(branch_id)
#
#         # Get filtered queryset based on parameters
#         queryset = self._apply_filters(request, branch_id)
#
#         # Get all User IDs for faster lookups
#         users = set(User.objects.all().values_list('id', flat=True))
#
#         # Get current date info for filtering
#         current_date = timezone.now().date()
#         current_month = current_date.month
#         current_year = current_date.year
#
#         # Get date filters for queries
#         date_filters, payment_date_filters = self._get_date_filters(request)
#
#         # Process all employees in parallel using concurrent.futures
#         with concurrent.futures.ThreadPoolExecutor(max_workers=min(32, len(queryset))) as executor:
#             process_employee_fn = partial(
#                 self._process_employee_data,
#                 users=users,
#                 date_filters=date_filters,
#                 payment_date_filters=payment_date_filters,
#                 current_month=current_month,
#                 current_year=current_year,
#                 request=request
#             )
#
#             # Execute processing in parallel
#             results = list(executor.map(process_employee_fn, queryset))
#
#         # Return response
#         return Response({
#             'results': results,
#             'count': len(results),
#             'filters_applied': bool(date_filters or payment_date_filters)
#         })
#
#     def _ensure_balance_records(self, branch_id):
#         """
#         Ensure all employees have a balance record.
#         This is done in bulk operations rather than one by one.
#         """
#         # Get all employees without a balance record
#         all_employees = Employees.objects.filter(branch_id=branch_id)
#         existing_balance_employees = EmployeeBalance.objects.filter(
#             employee__branch_id=branch_id
#         ).values_list('employee_id', flat=True)
#
#         # Find employees without balance records
#         employees_without_balance = [
#             emp for emp in all_employees
#             if emp.id not in existing_balance_employees
#         ]
#
#         # Bulk create balance records for those employees
#         if employees_without_balance:
#             balance_records = [
#                 EmployeeBalance(
#                     employee=emp,
#                     total_earned=0,
#                     total_paid=0,
#                     current_balance=0
#                 ) for emp in employees_without_balance
#             ]
#             EmployeeBalance.objects.bulk_create(balance_records)
#
#         # Update all balances in bulk (can be optimized further with raw SQL if needed)
#         for balance in EmployeeBalance.objects.filter(employee__branch_id=branch_id):
#             balance.update_balance()
#
#     def _apply_filters(self, request, branch_id):
#         """Apply filters to get the required queryset"""
#         queryset = EmployeeBalance.objects.filter(employee__branch_id=branch_id).select_related(
#             'employee',
#             'employee__department',
#             'employee__group',
#             'employee__branch',
#             'employee__user'
#         )
#
#         # Apply request filters
#         employee_id = request.query_params.get('employee_id')
#         department_id = request.query_params.get('department_id')
#         group_id = request.query_params.get('group_id')
#         param_branch_id = request.query_params.get('branch_id')
#         status = request.query_params.get('status')
#         debt_only = request.query_params.get('debt_only', '').lower() == 'true'
#         search = request.query_params.get('search', '')
#
#         if employee_id:
#             queryset = queryset.filter(employee_id=employee_id)
#         if department_id:
#             queryset = queryset.filter(employee__department_id=department_id)
#         if group_id:
#             queryset = queryset.filter(employee__group_id=group_id)
#         if param_branch_id:
#             queryset = queryset.filter(employee__branch_id=param_branch_id)
#         if status:
#             queryset = queryset.filter(employee__status=status)
#         if debt_only:
#             queryset = queryset.filter(current_balance__lt=0)
#         if search:
#             queryset = queryset.filter(
#                 Q(employee__name__icontains=search) |
#                 Q(employee__phone__icontains=search)
#             )
#
#         # Apply sorting
#         sort_by = request.query_params.get('sort_by', 'last_updated')
#         sort_dir = request.query_params.get('sort_dir', 'desc')
#
#         valid_sort_fields = [
#             'total_earned', 'total_paid', 'current_balance',
#             'last_updated', 'employee__name'
#         ]
#
#         if sort_by not in valid_sort_fields:
#             sort_by = 'last_updated'
#
#         if sort_dir == 'asc':
#             sort_field = sort_by
#         else:
#             sort_field = f'-{sort_by}'
#
#         return queryset.order_by(sort_field)
#
#     def _get_date_filters(self, request):
#         """Extract and prepare date filters from the request"""
#         date_from = request.query_params.get('date_from')
#         date_to = request.query_params.get('date_to')
#         month = request.query_params.get('month')
#         year = request.query_params.get('year')
#
#         date_filters = {}
#         payment_date_filters = {}
#
#         if date_from:
#             try:
#                 date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
#                 date_filters['date__gte'] = date_from_obj
#                 payment_date_filters['payment_date__date__gte'] = date_from_obj
#             except ValueError:
#                 pass
#
#         if date_to:
#             try:
#                 date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
#                 date_filters['date__lte'] = date_to_obj
#                 payment_date_filters['payment_date__date__lte'] = date_to_obj
#             except ValueError:
#                 pass
#
#         if month and month.isdigit() and 1 <= int(month) <= 12:
#             month_int = int(month)
#             date_filters['date__month'] = month_int
#             payment_date_filters['payment_date__month'] = month_int
#
#         if year and year.isdigit() and len(year) == 4:
#             year_int = int(year)
#             date_filters['date__year'] = year_int
#             payment_date_filters['payment_date__year'] = year_int
#
#         return date_filters, payment_date_filters
#
#     def _process_employee_data(self, balance, users, date_filters, payment_date_filters,
#                                current_month, current_year, request):
#         """Process data for a single employee - optimized for parallel execution"""
#         employee = balance.employee
#
#         # Optimize queries by selecting exact columns we need and using aggregation
#         employee_id = employee.id
#
#         # Process all necessary data in one function for better parallelization
#         # Get total salary earned (always get the complete total regardless of date filters)
#         total_salary_earned = Salary.objects.filter(
#             employee_id=employee_id
#         ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get filtered salary earned if date filters are present
#         filtered_salary_earned = total_salary_earned
#         if date_filters:
#             filtered_salary_earned = Salary.objects.filter(
#                 employee_id=employee_id,
#                 **date_filters
#             ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get total salary paid (always get the complete total)
#         total_salary_paid = SalaryPayment.objects.filter(
#             employee_id=employee_id,
#             payment_type='SALARY'
#         ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get filtered salary paid if date filters are present
#         filtered_salary_paid = total_salary_paid
#         if payment_date_filters:
#             filtered_salary_paid = SalaryPayment.objects.filter(
#                 employee_id=employee_id,
#                 payment_type='SALARY',
#                 **payment_date_filters
#             ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get this month's salary payments
#         current_month_salary = SalaryPayment.objects.filter(
#             employee_id=employee_id,
#             payment_type='SALARY',
#             payment_date__month=current_month,
#             payment_date__year=current_year
#         ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get total advances (always get the complete total)
#         total_advances = SalaryPayment.objects.filter(
#             employee_id=employee_id,
#             payment_type='ADVANCE'
#         ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get filtered advances if date filters are present
#         filtered_advances = total_advances
#         if payment_date_filters:
#             filtered_advances = SalaryPayment.objects.filter(
#                 employee_id=employee_id,
#                 payment_type='ADVANCE',
#                 **payment_date_filters
#             ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get this month's advance payments
#         current_month_advance = SalaryPayment.objects.filter(
#             employee_id=employee_id,
#             payment_type='ADVANCE',
#             payment_date__month=current_month,
#             payment_date__year=current_year
#         ).aggregate(total=Coalesce(Sum('amount'), 0, output_field=DecimalField()))['total']
#
#         # Get employee loans information
#         total_loans = EmployeeLoan.objects.filter(
#             employee_id=employee_id,
#             status__in=['ACTIVE', 'PARTIALLY_PAID']
#         ).aggregate(
#             total=Coalesce(Sum('remaining_amount'), 0, output_field=DecimalField())
#         )['total']
#
#         # Calculate current debt
#         current_debt = max(0, float(total_salary_earned) - float(total_salary_paid) - float(total_advances))
#
#         # Create serializer with additional data
#         serializer = EmployeeBalanceSerializer(balance, context={'request': request})
#         result_data = serializer.data
#
#         # Add additional calculated fields manually
#         result_data['current_balance'] = balance.current_balance
#         result_data['total_earned'] = total_salary_earned
#         result_data['total_paid'] = total_salary_paid + total_advances
#         result_data['total_salary_earned'] = total_salary_earned
#         result_data['total_salary_paid'] = total_salary_paid
#         result_data['total_advances'] = total_advances
#         result_data['current_debt'] = current_debt
#         result_data['filtered_earned'] = filtered_salary_earned if date_filters else total_salary_earned
#         result_data['filtered_paid'] = (
#             filtered_salary_paid + filtered_advances if payment_date_filters
#             else total_salary_paid + total_advances
#         )
#         result_data['current_month_salary'] = current_month_salary
#         result_data['current_month_advance'] = current_month_advance
#         result_data['total_loans'] = total_loans
#
#         # Add employee information
#         result_data['employee_name'] = employee.name
#         result_data['employee_username'] = employee.user.username if employee.user_id in users else ''
#         result_data['employee_phone'] = employee.phone
#         result_data['employee_status'] = employee.status
#         result_data['department'] = employee.department.name if employee.department else None
#         result_data['department_id'] = employee.department.id if employee.department else None
#         result_data['group'] = employee.group.name if employee.group else None
#         result_data['group_id'] = employee.group.id if employee.group else None
#         result_data['branch'] = employee.branch.name if employee.branch else None
#
#         return result_data

class SummaryBalanceView(APIView):
    """
    Summary Balance API
    Provides aggregated financial information with basic trends
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Get financial summary with optional filtering

        Query parameters:

        Organization filters:
            - department_id:  Bo'lim bo'yicha filterlash
            - group_id:       Guruh bo'yicha filterlash
            - branch_id:      Filial bo'yicha filterlash
            - status:         Hodim statusi bo'yicha filterlash

        Vaqt filterlari:
            - date_from:      Shu sanadan boshlab ma'lumotlarni ko'rsatish (format: YYYY-MM-DD)
            - date_to:        Shu sanagacha ma'lumotlarni ko'rsatish (format: YYYY-MM-DD)
            - month:          Oy bo'yicha filterlash (1-12)
            - year:           Yil bo'yicha filterlash (masalan: 2025)
            - period:         Davr ('6m' - oxirgi 6 oy, '1y' - oxirgi yil, 'all' - barcha)
        """
        # Use branch_id from request if it exists
        branch_id = getattr(request, 'branch_id', None)

        # Ensure all employee balances are up-to-date first
        employees = Employees.objects.filter(branch_id=branch_id).all()

        for employee in employees:
            balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={
                    'total_earned': 0,
                    'total_paid': 0,
                    'current_balance': 0
                }
            )
            balance.update_balance()

        # Base queryset for employees
        if branch_id:
            employees_queryset = Employees.objects.filter(branch_id=branch_id)
        else:
            employees_queryset = Employees.objects.all()

        # Apply organization filters
        department_id = request.query_params.get('department_id')
        group_id = request.query_params.get('group_id')
        param_branch_id = request.query_params.get('branch_id')
        status = request.query_params.get('status')

        if department_id:
            employees_queryset = employees_queryset.filter(department_id=department_id)

        if group_id:
            employees_queryset = employees_queryset.filter(group_id=group_id)

        if param_branch_id:
            employees_queryset = employees_queryset.filter(branch_id=param_branch_id)

        if status:
            employees_queryset = employees_queryset.filter(status=status)

        # Get employee IDs for filtered employees
        employee_ids = employees_queryset.values_list('id', flat=True)

        # Get active employee count
        active_employee_count = employees_queryset.filter(status='ACTIVE').count()

        # Prepare date filters
        date_from = request.query_params.get('date_from')
        date_to = request.query_params.get('date_to')
        month = request.query_params.get('month')
        year = request.query_params.get('year')
        period = request.query_params.get('period', '6m')  # Default to last 6 months

        # Get current date and compute default period if needed
        current_date = timezone.now().date()

        # If no specific date filters provided, compute based on period
        if not any([date_from, date_to, month, year]):
            if period == '6m':
                date_from_obj = current_date - timedelta(days=180)
            elif period == '1y':
                date_from_obj = current_date - timedelta(days=365)
            elif period == '3m':
                date_from_obj = current_date - timedelta(days=90)
            elif period == 'all':
                date_from_obj = None
            else:
                date_from_obj = current_date - timedelta(days=180)  # Default to 6 months

            date_to_obj = current_date
        else:
            # Process date range if provided
            if date_from:
                try:
                    date_from_obj = datetime.strptime(date_from, '%Y-%m-%d').date()
                except ValueError:
                    date_from_obj = current_date - timedelta(days=180)
            else:
                date_from_obj = None

            if date_to:
                try:
                    date_to_obj = datetime.strptime(date_to, '%Y-%m-%d').date()
                except ValueError:
                    date_to_obj = current_date
            else:
                date_to_obj = current_date

        # Process month and year if provided
        if month and month.isdigit() and 1 <= int(month) <= 12:
            month_int = int(month)
        else:
            month_int = None

        if year and year.isdigit() and len(year) == 4:
            year_int = int(year)
        else:
            year_int = None

        # Construct date filters
        salary_date_filters = {}
        payment_date_filters = {}

        if date_from_obj:
            salary_date_filters['date__gte'] = date_from_obj
            payment_date_filters['payment_date__date__gte'] = date_from_obj

        if date_to_obj:
            salary_date_filters['date__lte'] = date_to_obj
            payment_date_filters['payment_date__date__lte'] = date_to_obj

        if month_int:
            salary_date_filters['date__month'] = month_int
            payment_date_filters['payment_date__month'] = month_int

        if year_int:
            salary_date_filters['date__year'] = year_int
            payment_date_filters['payment_date__year'] = year_int

        # Get current month for this month's data
        current_month = current_date.month
        current_year = current_date.year

        # --------------
        # Total Balances
        # --------------

        # Get total employee balances
        total_balance = EmployeeBalance.objects.filter(
            employee_id__in=employee_ids
        ).aggregate(
            total_earned=Coalesce(Sum('total_earned'), 0, output_field=DecimalField()),
            total_paid=Coalesce(Sum('total_paid'), 0, output_field=DecimalField()),
            current_balance=Coalesce(Sum('current_balance'), 0, output_field=DecimalField())
        )

        # --------------
        # Filtered Totals
        # --------------

        # Total salary earned (filtered)
        total_salary_earned = Salary.objects.filter(
            employee_id__in=employee_ids,
            **salary_date_filters
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Total salary paid (filtered)
        total_salary_paid = SalaryPayment.objects.filter(
            employee_id__in=employee_ids,
            payment_type='SALARY',
            **payment_date_filters
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Total advance paid (filtered)
        total_advance_paid = SalaryPayment.objects.filter(
            employee_id__in=employee_ids,
            payment_type='ADVANCE',
            **payment_date_filters
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Total bonus paid (filtered)
        total_bonus_paid = SalaryPayment.objects.filter(
            employee_id__in=employee_ids,
            payment_type='BONUS',
            **payment_date_filters
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Calculate total payments
        total_payments = total_salary_paid + total_advance_paid + total_bonus_paid

        # --------------
        # Average Per Employee
        # --------------

        # Average earned per employee
        avg_earned_per_employee = 0
        if active_employee_count > 0:
            avg_earned_per_employee = float(total_salary_earned) / active_employee_count

        # Average total paid per employee
        avg_paid_per_employee = 0
        if active_employee_count > 0:
            avg_paid_per_employee = float(total_payments) / active_employee_count

        # --------------
        # Monthly Trends (Basic)
        # --------------

        monthly_trends = {
            'months': [],
            'earned': [],
            'paid': []
        }

        # Only generate trends if date range is provided
        if date_from_obj and date_to_obj:
            # Get monthly salary data
            monthly_salary = Salary.objects.filter(
                employee_id__in=employee_ids,
                date__gte=date_from_obj,
                date__lte=date_to_obj
            ).annotate(
                month=TruncMonth('date')
            ).values('month').annotate(
                total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
            ).order_by('month')

            # Get monthly payment data
            monthly_payment = SalaryPayment.objects.filter(
                employee_id__in=employee_ids,
                payment_date__date__gte=date_from_obj,
                payment_date__date__lte=date_to_obj
            ).annotate(
                month=TruncMonth('payment_date')
            ).values('month').annotate(
                total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
            ).order_by('month')

            # Convert to dictionaries for easier access
            salary_by_month = {item['month'].strftime('%Y-%m'): float(item['total']) for item in monthly_salary}
            payment_by_month = {item['month'].strftime('%Y-%m'): float(item['total']) for item in monthly_payment}

            # Get all unique months
            all_months = sorted(set(list(salary_by_month.keys()) + list(payment_by_month.keys())))

            # Build trends data
            for month in all_months:
                monthly_trends['months'].append(month)
                monthly_trends['earned'].append(salary_by_month.get(month, 0))
                monthly_trends['paid'].append(payment_by_month.get(month, 0))

        # --------------
        # Current Month Data
        # --------------

        # Current month salary payments
        current_month_salary = SalaryPayment.objects.filter(
            employee_id__in=employee_ids,
            payment_type='SALARY',
            payment_date__month=current_month,
            payment_date__year=current_year
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Current month advance payments
        current_month_advance = SalaryPayment.objects.filter(
            employee_id__in=employee_ids,
            payment_type='ADVANCE',
            payment_date__month=current_month,
            payment_date__year=current_year
        ).aggregate(
            total=Coalesce(Sum('amount'), 0, output_field=DecimalField())
        )['total']

        # Calculate company debt to employees (negative balance means company owes money)
        company_debt = EmployeeBalance.objects.filter(
            employee_id__in=employee_ids,
            current_balance__lt=0
        ).aggregate(
            total=Coalesce(Sum('current_balance'), 0, output_field=DecimalField())
        )['total']

        # Calculate employee debt to company (positive balance means employee owes money)
        employee_debt = EmployeeBalance.objects.filter(
            employee_id__in=employee_ids,
            current_balance__gt=0
        ).aggregate(
            total=Coalesce(Sum('current_balance'), 0, output_field=DecimalField())
        )['total']

        # Prepare the filtered balance
        filtered_balance = {
            'total_earned': total_salary_earned,
            'total_paid': total_payments,
            'current_balance': total_salary_earned - total_payments
        }

        # --------------
        # Prepare Response
        # --------------

        response_data = {
            # Total balance information (unfiltered)
            'total_balance': {
                'total_earned': total_balance['total_earned'],
                'total_paid': total_balance['total_paid'],
                'current_balance': total_balance['current_balance'],
                'company_debt_to_employees': abs(company_debt),
                'employee_debt_to_company': employee_debt
            },

            # Filtered period totals
            'filtered_balance': filtered_balance if salary_date_filters or payment_date_filters else total_balance,

            # Payment breakdowns
            'payment_breakdown': {
                'total_salary_paid': total_salary_paid,
                'total_advance_paid': total_advance_paid,
                'total_bonus_paid': total_bonus_paid,
                'total_all_payments': total_payments
            },

            # Average per employee
            'average_per_employee': {
                'avg_earned': avg_earned_per_employee,
                'avg_paid': avg_paid_per_employee
            },

            # Monthly trends (basic)
            'monthly_trends': monthly_trends,

            # Current month data
            'current_month': {
                'month': current_month,
                'year': current_year,
                'salary': current_month_salary,
                'advance': current_month_advance,
                'total': current_month_salary + current_month_advance
            },

            # Employee counts
            'employee_count': employees_queryset.count(),

            # Filter information
            'filters_applied': bool(salary_date_filters or payment_date_filters),
            'filter_info': {
                'department_id': department_id,
                'group_id': group_id,
                'branch_id': param_branch_id or branch_id,
                'status': status,
                'date_from': date_from_obj.strftime('%Y-%m-%d') if date_from_obj else None,
                'date_to': date_to_obj.strftime('%Y-%m-%d') if date_to_obj else None,
                'month': month_int,
                'year': year_int,
                'period': period
            }
        }

        return Response(response_data)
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
        if created or balance:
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
