from datetime import datetime

from django.db import transaction
from django.db.models import Sum, Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.loan import EmployeeLoanSerializer, LoanRepaymentSerializer
from employer.api.serializer.salarypayment import EmployeeAdvanceSerializer
from employer.api.serializer.salarypayment import SalaryPaymentSerializer
from employer.models.mdoels2 import OrderModels
from employer.models.models import Employees, Attendance
from employer.models.salary import (
    SalaryPayment, EmployeeAdvance,
    OrderModelBalance, OrderModelSalaryPayment, EmployeeBalance, EmployeeLoan, Salary, LoanRepayment
)


class AdvancePaymentUpdateView(APIView):
    """
    Avans to'lovini yangilash API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def patch(self, request, pk):
        """
        Avans to'lovini yangilash

        Path Parameter:
        - pk: Avans to'lovi ID si

        Request Body:
        {
            "amount": 1500000,                // Yangi summa
            "order_model_id": 46,             // Yangi order model ID
            "description": "Yangilangan izoh", // Yangi izoh
            "advance_type": "MONTH",          // MONTH, PERIOD, GENERAL
            "target_payment_period": "2023/5", // Avans qaysi oylik to'lovidan ushlab qolinadi (oy/yil)
            "month": 5,                       // Oy raqami (advance_type=MONTH bo'lganda)
            "year": 2023,                     // Yil (advance_type=MONTH bo'lganda)
            "period_start": "2023-05-01",     // Davr boshlanishi (advance_type=PERIOD bo'lganda)
            "period_end": "2023-05-30"        // Davr tugashi (advance_type=PERIOD bo'lganda)
        }
        """
        sid = transaction.savepoint()

        try:
            # Avans to'lovini olish
            advance = get_object_or_404(EmployeeAdvance, pk=pk)

            # Avans ushlab qolingan bo'lsa, uni yangilab bo'lmaydi
            if advance.is_deducted:
                return ApiResponse.error("Ushlab qolingan avans to'lovini yangilab bo'lmaydi")

            # Expense yozuvini olish
            expense = advance.expense
            if not expense:
                return ApiResponse.error("Avans uchun xarajat yozuvi topilmadi")

            updated_by = request.user.employee

            # Yangilanadigan ma'lumotlarni olish
            amount = request.data.get('amount')
            order_model_id = request.data.get('order_model_id')
            description = request.data.get('description')
            advance_type = request.data.get('advance_type')
            target_payment_period = request.data.get('target_payment_period')
            month = request.data.get('month')
            year = request.data.get('year')
            period_start = request.data.get('period_start')
            period_end = request.data.get('period_end')

            # Yangilanayotgan maydonlar haqiqatan ham berilganmi tekshirish
            if not any([amount, order_model_id, description, advance_type, target_payment_period,
                        month, year, period_start, period_end]):
                return ApiResponse.error("Yangilash uchun kamida bitta maydon ko'rsatilishi kerak")

            # Agar summa yangilanayotgan bo'lsa
            if amount is not None:
                try:
                    amount = float(amount)
                    if amount <= 0:
                        return ApiResponse.error(f"Noto'g'ri summa: {amount}")
                except (ValueError, TypeError):
                    return ApiResponse.error("Summa son formatida bo'lishi kerak")

                # Avvalgi va yangi summa orasidagi farqni hisoblash
                difference = amount - advance.amount

                # Income manbasi yetarli ekanligini tekshirish
                if difference > 0:  # Agar yangi summa kattaroq bo'lsa
                    income = expense.income_source
                    if income.remaining_amount < difference:
                        transaction.savepoint_rollback(sid)
                        return ApiResponse.error(
                            f"Income manbasida yetarli {income.currency} yo'q: "
                            f"Kerak {difference}, Mavjud {income.remaining_amount}"
                        )

                # Avans va expense yozuvlaridagi summani yangilash
                advance.amount = amount
                expense.amount = amount
                expense.uzs_equivalent = amount if expense.currency == 'UZS' else amount * expense.exchange_rate

                # OrderModelSalaryPayment'ni yangilash (agar mavjud bo'lsa)
                order_payment = OrderModelSalaryPayment.objects.filter(expense=expense).first()
                if order_payment:
                    order_payment.amount = amount
                    order_payment.save()

            # Agar order model yangilanayotgan bo'lsa
            if order_model_id and str(order_model_id) != str(getattr(advance.order_model, 'id', None)):
                # Yangi order modelni olish
                new_order_model = get_object_or_404(OrderModels, id=order_model_id)

                # OrderModel balansida yetarli mablag' borligini tekshirish
                new_model_balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=new_order_model,
                    defaults={
                        'initial_budget': new_order_model.rasxod * new_order_model.order.quantity,
                        'remaining_balance': new_order_model.rasxod * new_order_model.order.quantity
                    }
                )

                current_amount = amount if amount is not None else advance.amount

                if new_model_balance.remaining_balance < current_amount:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(
                        f"Yangi OrderModel balansida yetarli mablag' yo'q: "
                        f"Kerak {current_amount}, Mavjud {new_model_balance.remaining_balance}"
                    )

                # Eski order modelni saqlash
                old_order_model = advance.order_model

                # Avans va expense yozuvlaridagi order modelni yangilash
                advance.order_model = new_order_model
                expense.order_model = new_order_model

                # OrderModelSalaryPayment'ni yangilash
                order_payment = OrderModelSalaryPayment.objects.filter(expense=expense).first()
                if order_payment:
                    order_payment.order_model = new_order_model
                    order_payment.save()
                else:
                    # Agar mavjud bo'lmasa, yangi yozuv yaratish
                    OrderModelSalaryPayment.objects.create(
                        order_model=new_order_model,
                        payment_type='ADVANCE',
                        amount=advance.amount,
                        payment_date=advance.advance_date,
                        expense=expense,
                        employee=advance.employee,
                        description=advance.description,
                        created_by=updated_by
                    )

                # Eski va yangi order model balanslarini yangilash
                if old_order_model:
                    old_balance = OrderModelBalance.objects.filter(order_model=old_order_model).first()
                    if old_balance:
                        old_balance.update_balance()

                new_model_balance.update_balance()

            # Izohni yangilash
            if description:
                advance.description = description
                expense.description = description

            # Avans turini yangilash
            if advance_type and advance_type in ['MONTH', 'PERIOD', 'GENERAL']:
                advance.advance_type = advance_type

                # Avans turiga qarab maydonlarni tozalash
                if advance_type == 'MONTH':
                    advance.period_start = None
                    advance.period_end = None
                elif advance_type == 'PERIOD':
                    advance.month = None
                    advance.year = None
                elif advance_type == 'GENERAL':
                    advance.month = None
                    advance.year = None
                    advance.period_start = None
                    advance.period_end = None

            # Target payment period ni yangilash
            if target_payment_period:
                advance.target_payment_period = target_payment_period

            # Oy va yilni yangilash (agar avans turi MONTH bo'lsa)
            if advance.advance_type == 'MONTH' or advance_type == 'MONTH':
                if month is not None:
                    try:
                        month_int = int(month)
                        if not (1 <= month_int <= 12):
                            return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")
                        advance.month = month_int
                    except (ValueError, TypeError):
                        return ApiResponse.error("Oy butun son formatida bo'lishi kerak")

                if year is not None:
                    try:
                        year_int = int(year)
                        advance.year = year_int
                    except (ValueError, TypeError):
                        return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # Davr boshlanish va tugash vaqtlarini yangilash (agar avans turi PERIOD bo'lsa)
            if advance.advance_type == 'PERIOD' or advance_type == 'PERIOD':
                if period_start:
                    try:
                        period_start_date = datetime.strptime(period_start, '%Y-%m-%d').date()
                        advance.period_start = period_start_date
                    except ValueError:
                        return ApiResponse.error("Davr boshlanish sanasi noto'g'ri formatda: YYYY-MM-DD bo'lishi kerak")

                if period_end:
                    try:
                        period_end_date = datetime.strptime(period_end, '%Y-%m-%d').date()
                        advance.period_end = period_end_date
                    except ValueError:
                        return ApiResponse.error("Davr tugash sanasi noto'g'ri formatda: YYYY-MM-DD bo'lishi kerak")

            # O'zgarishlarni saqlash
            expense.save()
            advance.save()

            # Xodim balansini yangilash
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=advance.employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )
            employee_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash
            expense.income_source.update_remaining_amount()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success(
                "Avans to'lovi muvaffaqiyatli yangilandi",
                EmployeeAdvanceSerializer(advance).data
            )

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Avans to'lovini yangilashda xatolik: {str(e)}")


class AdvancePaymentDeleteView(APIView):
    """
    Avans to'lovini o'chirish API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def delete(self, request, pk):
        """
        Avans to'lovini o'chirish

        Path Parameter:
        - pk: Avans to'lovi ID si
        """
        sid = transaction.savepoint()

        try:
            # Avans to'lovini olish
            advance = get_object_or_404(EmployeeAdvance, pk=pk)

            # Avans ushlab qolingan bo'lsa, uni o'chirib bo'lmaydi
            if advance.is_deducted:
                return ApiResponse.error("Ushlab qolingan avans to'lovini o'chirib bo'lmaydi")

            # Expense yozuvini olish
            expense = advance.expense
            if not expense:
                return ApiResponse.error("Avans uchun xarajat yozuvi topilmadi")

            # Avans ma'lumotlarini saqlash (javob qaytarish uchun)
            advance_data = EmployeeAdvanceSerializer(advance).data

            # Order payment yozuvini o'chirish
            OrderModelSalaryPayment.objects.filter(expense=expense).delete()

            # Order model balansini yangilash
            if advance.order_model:
                model_balance = OrderModelBalance.objects.filter(order_model=advance.order_model).first()
                if model_balance:
                    model_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash (expense o'chirilishidan oldin)
            if expense.income_source:
                income = expense.income_source
                income.remaining_amount += expense.uzs_equivalent
                income.is_fully_spent = False
                income.save()

            # Expense va avansni o'chirish
            expense.delete()
            advance.delete()

            # Xodim balansini yangilash
            employee = get_object_or_404(Employees, id=advance_data['employee'])
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )
            employee_balance.update_balance()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Avans to'lovi muvaffaqiyatli o'chirildi", advance_data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Avans to'lovini o'chirishda xatolik: {str(e)}")


class EmployeeAdvancePeriodsView(APIView):
    """
    Xodimning avans to'lovlari davrlari ro'yxati
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, employee_id):
        """
        Xodimning avans to'lovlari davrlarini olish

        Path Parameter:
        - employee_id: Xodim ID si

        Query Parameters:
        - year: Yil bo'yicha filtrlash
        - status: Status bo'yicha filtrlash (deducted, active)
        """
        try:
            # Xodimni olish
            employee = get_object_or_404(Employees, id=employee_id)

            # Yil va status bo'yicha filtrlash
            year = request.query_params.get('year')
            status = request.query_params.get('status')

            filter_kwargs = {'employee': employee}

            if year:
                try:
                    year_int = int(year)
                    filter_kwargs['year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            if status:
                if status.lower() == 'deducted':
                    filter_kwargs['is_deducted'] = True
                elif status.lower() == 'active':
                    filter_kwargs['is_deducted'] = False

            # Avans to'lovlarini olish
            advances = EmployeeAdvance.objects.filter(**filter_kwargs).order_by('-advance_date')

            # Davrlarni tayyorlash
            periods = []
            for advance in advances:
                # Davr nomi
                period_name = ""

                if advance.advance_type == 'MONTH' and advance.month and advance.year:
                    month_names = {
                        1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                        5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                        9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
                    }
                    month_name = month_names.get(advance.month, str(advance.month))
                    period_name = f"{month_name} {advance.year}"
                elif advance.advance_type == 'PERIOD' and advance.period_start and advance.period_end:
                    period_name = f"{advance.period_start.strftime('%d.%m.%Y')} - {advance.period_end.strftime('%d.%m.%Y')}"
                else:
                    # Agar davr ko'rsatilmagan bo'lsa, avans vaqtini olish
                    period_name = f"Avans: {advance.advance_date.strftime('%d.%m.%Y')}"

                periods.append({
                    'id': advance.id,
                    'period_name': period_name,
                    'advance_date': advance.advance_date,
                    'amount': advance.amount,
                    'advance_type': advance.advance_type,
                    'month': advance.month,
                    'year': advance.year,
                    'period_start': advance.period_start,
                    'period_end': advance.period_end,
                    'is_deducted': advance.is_deducted,
                    'target_payment_period': advance.target_payment_period,
                    'description': advance.description
                })

            return ApiResponse.success(
                "Xodimning avans to'lovlari davrlari",
                {
                    'employee': {
                        'id': employee.id,
                        'name': employee.name
                    },
                    'periods': periods
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Davrlarni olishda xatolik: {str(e)}")


class AdvancePaymentDetailView(APIView):
    """
    Avans to'lovi tafsilotlari
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, advance_id):
        """
        Avans to'lovi tafsilotlarini olish

        Path Parameter:
        - advance_id: Avans to'lovi ID si
        """
        try:
            # Avans to'lovini olish
            advance = get_object_or_404(EmployeeAdvance, id=advance_id)

            # Expense ma'lumotlarini olish
            expense = advance.expense
            expense_data = None
            if expense:
                expense_data = {
                    'id': expense.id,
                    'expense_type': expense.expense_type,
                    'amount': expense.amount,
                    'currency': expense.currency,
                    'uzs_equivalent': expense.uzs_equivalent,
                    'expense_date': expense.expense_date,
                    'income_source_id': expense.income_source_id if expense.income_source else None,
                    'created_by': expense.created_by.name if expense.created_by else None,
                    'created_at': expense.created_at
                }

            # OrderModel ma'lumotlarini olish
            order_model = advance.order_model
            order_model_data = None
            if order_model:
                model_name = order_model.model.name if order_model.model else "Nomsiz model"
                order_name = order_model.order.name if order_model.order else "Nomsiz buyurtma"

                order_model_data = {
                    'id': order_model.id,
                    'model_name': model_name,
                    'order_name': order_name,
                    'order_id': order_model.order_id if order_model.order else None
                }

            # Xodim ma'lumotlarini olish
            employee = advance.employee
            employee_data = {
                'id': employee.id,
                'name': employee.name,
                'phone': employee.phone,
                'department': employee.department.name if employee.department else None,
                'group': employee.group.name if employee.group else None
            }

            # Davr ma'lumotlari
            period_data = {}
            if advance.advance_type == 'MONTH' and advance.month and advance.year:
                month_names = {
                    1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                    5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                    9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
                }
                month_name = month_names.get(advance.month, str(advance.month))
                period_data['name'] = f"{month_name} {advance.year}"
                period_data['type'] = 'MONTH'
                period_data['month'] = advance.month
                period_data['year'] = advance.year
            elif advance.advance_type == 'PERIOD' and advance.period_start and advance.period_end:
                period_data[
                    'name'] = f"{advance.period_start.strftime('%d.%m.%Y')} - {advance.period_end.strftime('%d.%m.%Y')}"
                period_data['type'] = 'PERIOD'
                period_data['start'] = advance.period_start
                period_data['end'] = advance.period_end
            else:
                period_data['name'] = f"Avans: {advance.advance_date.strftime('%d.%m.%Y')}"
                period_data['type'] = 'GENERAL'

            # Ushlab qolinadigan oylik to'lovi (agar ko'rsatilgan bo'lsa)
            target_salary_payment = None
            if advance.target_payment_period and advance.is_deducted:
                try:
                    month, year = advance.target_payment_period.split('/')
                    month = int(month)
                    year = int(year)

                    salary_payment = SalaryPayment.objects.filter(
                        employee=employee,
                        month=month,
                        year=year,
                        payment_type='SALARY'
                    ).first()

                    if salary_payment:
                        target_salary_payment = {
                            'id': salary_payment.id,
                            'amount': salary_payment.amount,
                            'payment_date': salary_payment.payment_date,
                            'description': salary_payment.description
                        }
                except:
                    pass

            # Natijani tayyorlash
            result = {
                'id': advance.id,
                'amount': advance.amount,
                'advance_date': advance.advance_date,
                'description': advance.description,
                'advance_type': advance.advance_type,
                'period': period_data,
                'is_deducted': advance.is_deducted,
                'target_payment_period': advance.target_payment_period,
                'target_salary_payment': target_salary_payment,
                'employee': employee_data,
                'expense': expense_data,
                'order_model': order_model_data,
                'created_by': advance.created_by.name if advance.created_by else None,
                'created_at': advance.created_at
            }

            return ApiResponse.success("Avans to'lovi tafsilotlari", result)

        except Exception as e:
            return ApiResponse.error(f"Tafsilotlarni olishda xatolik: {str(e)}")


class AdvancePaymentsByDateView(APIView):
    """
    Ma'lum davrga to'g'ri keladigan avans to'lovlari
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Ma'lum davrga to'g'ri keladigan avans to'lovlarini olish

        Query Parameters:
        - start_date: Davr boshlanishi (format: YYYY-MM-DD)
        - end_date: Davr tugashi (format: YYYY-MM-DD)
        - month: Oy raqami (1-12)
        - year: Yil (masalan: 2023)
        - status: Status bo'yicha filtrlash (deducted, active, all)
        - group_by: Guruhlash turi (day, month, employee, none) - default: none
        """
        try:
            # Filter parametrlarini olish
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')
            month = request.query_params.get('month')
            year = request.query_params.get('year')
            status = request.query_params.get('status', 'all')
            group_by = request.query_params.get('group_by', 'none')

            # Kamida bitta vaqt parametri berilishi kerak
            if not any([start_date, end_date, month, year]):
                return ApiResponse.error(
                    "Kamida bitta vaqt parametri (start_date, end_date, month, year) berilishi kerak")

            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Oy va yil bo'yicha filtrlash
            if month and year:
                try:
                    month_int = int(month)
                    year_int = int(year)

                    if not (1 <= month_int <= 12):
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")

                    filters['month'] = month_int
                    filters['year'] = year_int

                except (ValueError, TypeError):
                    return ApiResponse.error("Oy va yil butun son formatida bo'lishi kerak")

            # Start date va end date bo'yicha filtrlash
            if start_date or end_date:
                if start_date:
                    try:
                        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
                        filters['advance_date__date__gte'] = start_date_obj
                    except ValueError:
                        return ApiResponse.error("start_date formati noto'g'ri: YYYY-MM-DD bo'lishi kerak")

                if end_date:
                    try:
                        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                        filters['advance_date__date__lte'] = end_date_obj
                    except ValueError:
                        return ApiResponse.error("end_date formati noto'g'ri: YYYY-MM-DD bo'lishi kerak")

            # Status bo'yicha filtrlash
            if status != 'all':
                if status == 'deducted':
                    filters['is_deducted'] = True
                elif status == 'active':
                    filters['is_deducted'] = False

            # Avans to'lovlari
            advances = EmployeeAdvance.objects.filter(**filters).select_related('employee', 'order_model').order_by(
                '-advance_date')

            # Guruhlash turini qo'llash
            if group_by == 'day':
                return self._group_by_day(advances)
            elif group_by == 'month':
                return self._group_by_month(advances)
            elif group_by == 'employee':
                return self._group_by_employee(advances)
            else:
                return self._no_grouping(advances)

        except Exception as e:
            return ApiResponse.error(f"Avans to'lovlarini olishda xatolik: {str(e)}")

    def _no_grouping(self, advances):
        """Avans to'lovlarini guruhlashsiz qaytarish"""
        advance_data = []
        for advance in advances:
            # Davr tavsifi
            period_desc = ""
            if advance.advance_type == 'MONTH' and advance.month and advance.year:
                period_desc = f"{self._get_month_name(advance.month)} {advance.year}"
            elif advance.advance_type == 'PERIOD' and advance.period_start and advance.period_end:
                period_desc = f"{advance.period_start.strftime('%d.%m.%Y')} - {advance.period_end.strftime('%d.%m.%Y')}"
            else:
                period_desc = advance.advance_date.strftime('%d.%m.%Y')

            # OrderModel ma'lumotlari
            order_model_info = None
            if advance.order_model:
                order_model_info = {
                    'id': advance.order_model.id,
                    'name': advance.order_model.model.name if advance.order_model.model else "Nomsiz model",
                    'order_name': advance.order_model.order.name if advance.order_model.order else "Nomsiz buyurtma"
                }

            advance_data.append({
                'id': advance.id,
                'amount': advance.amount,
                'advance_date': advance.advance_date,
                'is_deducted': advance.is_deducted,
                'advance_type': advance.advance_type,
                'period_description': period_desc,
                'target_payment_period': advance.target_payment_period,
                'employee': {
                    'id': advance.employee.id,
                    'name': advance.employee.name,
                    'department': advance.employee.department.name if advance.employee.department else None,
                    'group': advance.employee.group.name if advance.employee.group else None
                },
                'order_model': order_model_info,
                'description': advance.description,
                'created_by': advance.created_by.name if advance.created_by else None,
                'created_at': advance.created_at
            })

        total_amount = sum(advance.amount for advance in advances)
        active_amount = sum(advance.amount for advance in advances if not advance.is_deducted)
        deducted_amount = sum(advance.amount for advance in advances if advance.is_deducted)

        return ApiResponse.success(
            "Avans to'lovlari ro'yxati",
            {
                'advances': advance_data,
                'summary': {
                    'total_amount': total_amount,
                    'active_amount': active_amount,
                    'deducted_amount': deducted_amount,
                    'total_count': len(advance_data),
                    'active_count': sum(1 for a in advances if not a.is_deducted),
                    'deducted_count': sum(1 for a in advances if a.is_deducted)
                }
            }
        )

    def _group_by_day(self, advances):
        """Avans to'lovlarini kunlar bo'yicha guruhlash"""
        # Kunlar bo'yicha guruhlash
        days_data = {}

        # Avans to'lovlarini kunlar bo'yicha guruhlash
        for advance in advances:
            day_key = advance.advance_date.date().strftime('%Y-%m-%d')

            if day_key not in days_data:
                days_data[day_key] = {
                    'date': advance.advance_date.date(),
                    'day': advance.advance_date.day,
                    'month': advance.advance_date.month,
                    'year': advance.advance_date.year,
                    'month_name': self._get_month_name(advance.advance_date.month),
                    'advance_count': 0,
                    'advance_amount': 0,
                    'active_count': 0,
                    'active_amount': 0,
                    'deducted_count': 0,
                    'deducted_amount': 0,
                    'advances': []
                }

            days_data[day_key]['advance_count'] += 1
            days_data[day_key]['advance_amount'] += advance.amount

            if advance.is_deducted:
                days_data[day_key]['deducted_count'] += 1
                days_data[day_key]['deducted_amount'] += advance.amount
            else:
                days_data[day_key]['active_count'] += 1
                days_data[day_key]['active_amount'] += advance.amount

            # OrderModel ma'lumotlari
            order_model_info = None
            if advance.order_model:
                order_model_info = {
                    'id': advance.order_model.id,
                    'name': advance.order_model.model.name if advance.order_model.model else "Nomsiz model",
                    'order_name': advance.order_model.order.name if advance.order_model.order else "Nomsiz buyurtma"
                }

            days_data[day_key]['advances'].append({
                'id': advance.id,
                'amount': advance.amount,
                'advance_date': advance.advance_date,
                'is_deducted': advance.is_deducted,
                'employee': {
                    'id': advance.employee.id,
                    'name': advance.employee.name
                },
                'order_model': order_model_info,
                'description': advance.description
            })

        # Natijani ro'yxatga o'tkazish va sanalar bo'yicha saralash
        days_list = sorted(list(days_data.values()), key=lambda x: x['date'], reverse=True)

        # Umumiy statistika
        total_amount = sum(advance.amount for advance in advances)
        active_amount = sum(advance.amount for advance in advances if not advance.is_deducted)
        deducted_amount = sum(advance.amount for advance in advances if advance.is_deducted)

        return ApiResponse.success(
            "Kunlar bo'yicha avans to'lovlari",
            {
                'days': days_list,
                'summary': {
                    'total_amount': total_amount,
                    'active_amount': active_amount,
                    'deducted_amount': deducted_amount,
                    'count_advances': len(advances),
                    'active_count': sum(1 for a in advances if not a.is_deducted),
                    'deducted_count': sum(1 for a in advances if a.is_deducted),
                    'count_days': len(days_list)
                }
            }
        )

    def _group_by_month(self, advances):
        """Avans to'lovlarini oylar bo'yicha guruhlash"""
        # Oylar bo'yicha guruhlash
        months_data = {}

        # Avans to'lovlarini oylar bo'yicha guruhlash
        for advance in advances:
            month_key = f"{advance.advance_date.year}-{advance.advance_date.month:02d}"

            if month_key not in months_data:
                months_data[month_key] = {
                    'month': advance.advance_date.month,
                    'year': advance.advance_date.year,
                    'month_name': self._get_month_name(advance.advance_date.month),
                    'advance_count': 0,
                    'advance_amount': 0,
                    'active_count': 0,
                    'active_amount': 0,
                    'deducted_count': 0,
                    'deducted_amount': 0
                }

            months_data[month_key]['advance_count'] += 1
            months_data[month_key]['advance_amount'] += advance.amount

            if advance.is_deducted:
                months_data[month_key]['deducted_count'] += 1
                months_data[month_key]['deducted_amount'] += advance.amount
            else:
                months_data[month_key]['active_count'] += 1
                months_data[month_key]['active_amount'] += advance.amount

        # Natijani ro'yxatga o'tkazish va sanalar bo'yicha saralash
        months_list = sorted(list(months_data.values()), key=lambda x: (x['year'], x['month']), reverse=True)

        # Umumiy statistika
        total_amount = sum(advance.amount for advance in advances)
        active_amount = sum(advance.amount for advance in advances if not advance.is_deducted)
        deducted_amount = sum(advance.amount for advance in advances if advance.is_deducted)

        return ApiResponse.success(
            "Oylar bo'yicha avans to'lovlari",
            {
                'months': months_list,
                'summary': {
                    'total_amount': total_amount,
                    'active_amount': active_amount,
                    'deducted_amount': deducted_amount,
                    'count_advances': len(advances),
                    'active_count': sum(1 for a in advances if not a.is_deducted),
                    'deducted_count': sum(1 for a in advances if a.is_deducted),
                    'count_months': len(months_list)
                }
            }
        )

    def _group_by_employee(self, advances):
        """Avans to'lovlarini xodimlar bo'yicha guruhlash"""
        # Xodimlar bo'yicha guruhlash
        employees_data = {}

        # Avans to'lovlarini xodimlar bo'yicha guruhlash
        for advance in advances:
            employee_key = str(advance.employee.id)

            if employee_key not in employees_data:
                employees_data[employee_key] = {
                    'employee_id': advance.employee.id,
                    'employee_name': advance.employee.name,
                    'department': advance.employee.department.name if advance.employee.department else None,
                    'group': advance.employee.group.name if advance.employee.group else None,
                    'advance_count': 0,
                    'advance_amount': 0,
                    'active_count': 0,
                    'active_amount': 0,
                    'deducted_count': 0,
                    'deducted_amount': 0,
                    'advances': []
                }

            employees_data[employee_key]['advance_count'] += 1
            employees_data[employee_key]['advance_amount'] += advance.amount

            if advance.is_deducted:
                employees_data[employee_key]['deducted_count'] += 1
                employees_data[employee_key]['deducted_amount'] += advance.amount
            else:
                employees_data[employee_key]['active_count'] += 1
                employees_data[employee_key]['active_amount'] += advance.amount

            # Davr tavsifi
            period_desc = ""
            if advance.advance_type == 'MONTH' and advance.month and advance.year:
                period_desc = f"{self._get_month_name(advance.month)} {advance.year}"
            elif advance.advance_type == 'PERIOD' and advance.period_start and advance.period_end:
                period_desc = f"{advance.period_start.strftime('%d.%m.%Y')} - {advance.period_end.strftime('%d.%m.%Y')}"
            else:
                period_desc = advance.advance_date.strftime('%d.%m.%Y')

            employees_data[employee_key]['advances'].append({
                'id': advance.id,
                'amount': advance.amount,
                'advance_date': advance.advance_date,
                'is_deducted': advance.is_deducted,
                'period_description': period_desc,
                'description': advance.description
            })

        # Natijani ro'yxatga o'tkazish va xodim nomi bo'yicha saralash
        employees_list = sorted(list(employees_data.values()), key=lambda x: x['employee_name'])

        # Umumiy statistika
        total_amount = sum(advance.amount for advance in advances)
        active_amount = sum(advance.amount for advance in advances if not advance.is_deducted)
        deducted_amount = sum(advance.amount for advance in advances if advance.is_deducted)

        return ApiResponse.success(
            "Xodimlar bo'yicha avans to'lovlari",
            {
                'employees': employees_list,
                'summary': {
                    'total_amount': total_amount,
                    'active_amount': active_amount,
                    'deducted_amount': deducted_amount,
                    'count_advances': len(advances),
                    'active_count': sum(1 for a in advances if not a.is_deducted),
                    'deducted_count': sum(1 for a in advances if a.is_deducted),
                    'count_employees': len(employees_list)
                }
            }
        )

    def _get_month_name(self, month):
        """Oy raqamidan oy nomini olish"""
        month_names = {
            1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
            5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
            9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
        }
        return month_names.get(month, str(month))


class AdvancePaymentSummaryByDateView(APIView):
    """
    Avans to'lovlari sanalar bo'yicha umumiy ro'yxati

    Bu view har bir sanada nechta xodimga qancha avans berilganini
    umumiy ko'rinishda qaytaradi.
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Avans to'lovlari umumiy ma'lumotlarini sanalar bo'yicha olish

        Query Parameters:
        - year: Yil bo'yicha filtrlash (masalan: 2023)
        - month: Oy bo'yicha filtrlash (1-12)
        - status: Status bo'yicha filtrlash (deducted, active, all)
        """
        try:
            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Yil bo'yicha filtrlash
            year = request.query_params.get('year')
            if year:
                try:
                    year_int = int(year)
                    filters['advance_date__year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # Oy bo'yicha filtrlash
            month = request.query_params.get('month')
            if month:
                try:
                    month_int = int(month)
                    if not (1 <= month_int <= 12):
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")
                    filters['advance_date__month'] = month_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Oy butun son formatida bo'lishi kerak")

            # Status bo'yicha filtrlash
            status = request.query_params.get('status', 'all')
            if status != 'all':
                if status == 'deducted':
                    filters['is_deducted'] = True
                elif status == 'active':
                    filters['is_deducted'] = False

            # Har bir sana uchun ma'lumotlarni guruhlash
            date_summaries = EmployeeAdvance.objects.filter(**filters).annotate(
                date=TruncDate('advance_date')
            ).values('date').annotate(
                employee_count=Count('employee', distinct=True),
                advance_count=Count('id'),
                total_amount=Sum('amount')
            ).order_by('-date')

            # Oy nomlari
            month_names = {
                1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
            }

            # Natijani tayyorlash
            results = []
            for item in date_summaries:
                date_obj = item['date']

                results.append({
                    'date': date_obj,
                    'date_formatted': date_obj.strftime('%d.%m.%Y'),
                    'day': date_obj.day,
                    'month': date_obj.month,
                    'month_name': month_names.get(date_obj.month, str(date_obj.month)),
                    'year': date_obj.year,
                    'day_of_week': date_obj.weekday(),  # 0=Dushanba, 6=Yakshanba
                    'employee_count': item['employee_count'],
                    'advance_count': item['advance_count'],
                    'total_amount': item['total_amount'],
                })

            # Umumiy statistika
            total_amount = sum(item['total_amount'] for item in date_summaries)
            unique_employees = EmployeeAdvance.objects.filter(**filters).values('employee').distinct().count()

            return ApiResponse.success(
                "Avans to'lovlari sanalar bo'yicha umumiy ro'yxati",
                {
                    'dates': results,
                    'summary': {
                        'total_amount': total_amount,
                        'date_count': len(results),
                        'unique_employee_count': unique_employees,
                        'total_advance_count': sum(item['advance_count'] for item in date_summaries)
                    }
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Avans to'lovlari umumiy ma'lumotlarini olishda xatolik: {str(e)}")


class AdvancePaymentSummaryByMonthView(APIView):
    """
    Avans to'lovlari oylar bo'yicha umumiy ro'yxati

    Bu view har bir oyda nechta xodimga qancha avans berilganini
    umumiy ko'rinishda qaytaradi.
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Avans to'lovlari umumiy ma'lumotlarini oylar bo'yicha olish

        Query Parameters:
        - year: Yil bo'yicha filtrlash (masalan: 2023)
        - status: Status bo'yicha filtrlash (deducted, active, all)
        """
        try:
            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Yil bo'yicha filtrlash
            year = request.query_params.get('year')
            if year:
                try:
                    year_int = int(year)
                    filters['advance_date__year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # Status bo'yicha filtrlash
            status = request.query_params.get('status', 'all')
            if status != 'all':
                if status == 'deducted':
                    filters['is_deducted'] = True
                elif status == 'active':
                    filters['is_deducted'] = False

            # Har bir oy uchun ma'lumotlarni guruhlash
            month_summaries = EmployeeAdvance.objects.filter(**filters).values(
                'advance_date__year', 'advance_date__month'
            ).annotate(
                employee_count=Count('employee', distinct=True),
                advance_count=Count('id'),
                total_amount=Sum('amount')
            ).order_by('-advance_date__year', '-advance_date__month')

            # Oy nomlari
            month_names = {
                1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
            }

            # Natijani tayyorlash
            results = []
            for item in month_summaries:
                year = item['advance_date__year']
                month = item['advance_date__month']

                results.append({
                    'year': year,
                    'month': month,
                    'month_name': month_names.get(month, str(month)),
                    'period': f"{month_names.get(month, str(month))} {year}",
                    'period_key': f"{year}-{month:02d}",
                    'employee_count': item['employee_count'],
                    'advance_count': item['advance_count'],
                    'total_amount': item['total_amount'],
                })

            # Umumiy statistika
            total_amount = sum(item['total_amount'] for item in month_summaries)
            unique_employees = EmployeeAdvance.objects.filter(**filters).values('employee').distinct().count()

            return ApiResponse.success(
                "Avans to'lovlari oylar bo'yicha umumiy ro'yxati",
                {
                    'months': results,
                    'summary': {
                        'total_amount': total_amount,
                        'month_count': len(results),
                        'unique_employee_count': unique_employees,
                        'total_advance_count': sum(item['advance_count'] for item in month_summaries)
                    }
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Avans to'lovlari umumiy ma'lumotlarini olishda xatolik: {str(e)}")


class SalaryPaymentUpdateView(APIView):
    """
    Oylik to'lovini yangilash API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def patch(self, request, pk):
        """
        Oylik to'lovini yangilash

        Path Parameter:
        - pk: Oylik to'lovi ID si

        Request Body:
        {
            "amount": 2500000,                // Yangi summa
            "order_model_id": 46,             // Yangi order model ID
            "description": "Yangilangan izoh", // Yangi izoh
            "payment_type": "SALARY",          // SALARY, BONUS
            "period_type": "MONTHLY",          // MONTHLY, WEEKLY, DAILY, CUSTOM
            "period_start": "2023-01-01",      // Davr boshlanishi
            "period_end": "2023-01-31",        // Davr tugashi
            "month": 1,                        // Oy raqami
            "year": 2023                       // Yil
        }
        """
        sid = transaction.savepoint()

        try:
            # Oylik to'lovini olish
            payment = get_object_or_404(SalaryPayment, pk=pk)

            # Expense yozuvini olish
            expense = payment.expense
            if not expense:
                return ApiResponse.error("To'lov uchun xarajat yozuvi topilmadi")

            updated_by = request.user.employee

            # Yangilanadigan ma'lumotlarni olish
            amount = request.data.get('amount')
            order_model_id = request.data.get('order_model_id')
            description = request.data.get('description')
            payment_type = request.data.get('payment_type')
            period_type = request.data.get('period_type')
            period_start = request.data.get('period_start')
            period_end = request.data.get('period_end')
            month = request.data.get('month')
            year = request.data.get('year')

            # Yangilanayotgan maydonlar haqiqatan ham berilganmi tekshirish
            if not any([amount, order_model_id, description, payment_type, period_type,
                        period_start, period_end, month, year]):
                return ApiResponse.error("Yangilash uchun kamida bitta maydon ko'rsatilishi kerak")

            # Agar summa yangilanayotgan bo'lsa
            if amount is not None:
                try:
                    amount = float(amount)
                    if amount <= 0:
                        return ApiResponse.error(f"Noto'g'ri summa: {amount}")
                except (ValueError, TypeError):
                    return ApiResponse.error("Summa son formatida bo'lishi kerak")

                # Avvalgi va yangi summa orasidagi farqni hisoblash
                difference = amount - payment.amount

                # Income manbasi yetarli ekanligini tekshirish
                if difference > 0:  # Agar yangi summa kattaroq bo'lsa
                    income = expense.income_source
                    if income.remaining_amount < difference:
                        transaction.savepoint_rollback(sid)
                        return ApiResponse.error(
                            f"Income manbasida yetarli {income.currency} yo'q: "
                            f"Kerak {difference}, Mavjud {income.remaining_amount}"
                        )

                # To'lov va expense yozuvlaridagi summani yangilash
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
                # Yangi order modelni olish
                new_order_model = get_object_or_404(OrderModels, id=order_model_id)

                # OrderModel balansida yetarli mablag' borligini tekshirish
                new_model_balance, created = OrderModelBalance.objects.get_or_create(
                    order_model=new_order_model,
                    defaults={
                        'initial_budget': new_order_model.rasxod * new_order_model.order.quantity,
                        'remaining_balance': new_order_model.rasxod * new_order_model.order.quantity
                    }
                )

                current_amount = amount if amount is not None else payment.amount

                if new_model_balance.remaining_balance < current_amount:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(
                        f"Yangi OrderModel balansida yetarli mablag' yo'q: "
                        f"Kerak {current_amount}, Mavjud {new_model_balance.remaining_balance}"
                    )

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
                else:
                    # Agar mavjud bo'lmasa, yangi yozuv yaratish
                    OrderModelSalaryPayment.objects.create(
                        order_model=new_order_model,
                        payment_type=payment.payment_type,
                        amount=payment.amount,
                        payment_date=payment.payment_date,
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

                new_model_balance.update_balance()

            # Izohni yangilash
            if description:
                payment.description = description
                expense.description = description

            # To'lov turini yangilash
            if payment_type and payment_type in ['SALARY', 'BONUS']:
                payment.payment_type = payment_type
                expense.expense_type = payment_type

            # Davr turini yangilash
            if period_type and period_type in ['MONTHLY', 'WEEKLY', 'DAILY', 'CUSTOM']:
                payment.period_type = period_type

            # Davr boshlanish vaqtini yangilash
            if period_start:
                try:
                    period_start_date = datetime.strptime(period_start, '%Y-%m-%d').date()
                    payment.period_start = period_start_date
                except ValueError:
                    return ApiResponse.error("Davr boshlanish sanasi noto'g'ri formatda: YYYY-MM-DD bo'lishi kerak")

            # Davr tugash vaqtini yangilash
            if period_end:
                try:
                    period_end_date = datetime.strptime(period_end, '%Y-%m-%d').date()
                    payment.period_end = period_end_date
                except ValueError:
                    return ApiResponse.error("Davr tugash sanasi noto'g'ri formatda: YYYY-MM-DD bo'lishi kerak")

            # Oy va yilni yangilash
            if month is not None:
                try:
                    month_int = int(month)
                    if not (1 <= month_int <= 12):
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")
                    payment.month = month_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Oy butun son formatida bo'lishi kerak")

            if year is not None:
                try:
                    year_int = int(year)
                    payment.year = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # O'zgarishlarni saqlash
            expense.save()
            payment.save()

            # Xodim balansini yangilash
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=payment.employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )
            employee_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash
            expense.income_source.update_remaining_amount()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success(
                "Oylik to'lovi muvaffaqiyatli yangilandi",
                SalaryPaymentSerializer(payment).data
            )

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Oylik to'lovini yangilashda xatolik: {str(e)}")


class SalaryPaymentDeleteView(APIView):
    """
    Oylik to'lovini o'chirish API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def delete(self, request, pk):
        """
        Oylik to'lovini o'chirish

        Path Parameter:
        - pk: Oylik to'lovi ID si
        """
        sid = transaction.savepoint()

        try:
            # Oylik to'lovini olish
            payment = get_object_or_404(SalaryPayment, pk=pk)

            # Expense yozuvini olish
            expense = payment.expense
            if not expense:
                return ApiResponse.error("To'lov uchun xarajat yozuvi topilmadi")

            # To'lov ma'lumotlarini saqlash (javob qaytarish uchun)
            payment_data = SalaryPaymentSerializer(payment).data

            # OrderModelSalaryPayment'ni o'chirish
            OrderModelSalaryPayment.objects.filter(expense=expense).delete()

            # Order model balansini yangilash
            if payment.order_model:
                model_balance = OrderModelBalance.objects.filter(order_model=payment.order_model).first()
                if model_balance:
                    model_balance.update_balance()

            # Income manbasi qolgan miqdorini yangilash (expense o'chirilishidan oldin)
            if expense.income_source:
                income = expense.income_source
                income.remaining_amount += expense.uzs_equivalent
                income.is_fully_spent = False
                income.save()

            # Expense va to'lovni o'chirish
            expense.delete()
            payment.delete()

            # Xodim balansini yangilash
            employee = get_object_or_404(Employees, id=payment_data['employee'])
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )
            employee_balance.update_balance()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Oylik to'lovi muvaffaqiyatli o'chirildi", payment_data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Oylik to'lovini o'chirishda xatolik: {str(e)}")


class EmployeeSalaryPeriodsView(APIView):
    """
    Xodimning oylik to'lovlari davrlari ro'yxati
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, employee_id):
        """
        Xodimning oylik to'lovlari davrlarini olish

        Path Parameter:
        - employee_id: Xodim ID si

        Query Parameters:
        - year: Yil bo'yicha filtrlash
        - payment_type: To'lov turi bo'yicha filtrlash (SALARY, BONUS, all)
        """
        try:
            # Xodimni olish
            employee = get_object_or_404(Employees, id=employee_id)

            # Yil bo'yicha filtrlash
            year = request.query_params.get('year')
            payment_type = request.query_params.get('payment_type', 'all')

            filter_kwargs = {'employee': employee}

            if year:
                try:
                    year_int = int(year)
                    filter_kwargs['year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            if payment_type != 'all':
                filter_kwargs['payment_type'] = payment_type

            # Oylik to'lovlarini olish
            salary_payments = SalaryPayment.objects.filter(**filter_kwargs).order_by('-payment_date')

            # Davrlarni tayyorlash
            periods = []
            for payment in salary_payments:
                # Davr nomi
                period_name = ""

                if payment.period_type == 'MONTHLY' and payment.month and payment.year:
                    month_names = {
                        1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                        5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                        9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
                    }
                    month_name = month_names.get(payment.month, str(payment.month))
                    period_name = f"{month_name} {payment.year}"
                elif payment.period_type == 'CUSTOM' and payment.period_start and payment.period_end:
                    period_name = f"{payment.period_start.strftime('%d.%m.%Y')} - {payment.period_end.strftime('%d.%m.%Y')}"
                else:
                    # Agar davr ko'rsatilmagan bo'lsa, to'lov vaqtini olish
                    period_name = f"To'lov: {payment.payment_date.strftime('%d.%m.%Y')}"

                # OrderModel ma'lumotlari
                order_model_info = None
                if payment.order_model:
                    order_model_info = {
                        'id': payment.order_model.id,
                        'name': payment.order_model.model.name if payment.order_model.model else "Nomsiz model",
                        'order_name': payment.order_model.order.name if payment.order_model.order else "Nomsiz buyurtma"
                    }

                periods.append({
                    'id': payment.id,
                    'period_name': period_name,
                    'payment_date': payment.payment_date,
                    'amount': payment.amount,
                    'payment_type': payment.payment_type,
                    'period_type': payment.period_type,
                    'month': payment.month,
                    'year': payment.year,
                    'period_start': payment.period_start,
                    'period_end': payment.period_end,
                    'order_model': order_model_info,
                    'description': payment.description
                })

            # Xodim ma'lumotlari
            employee_data = {
                'id': employee.id,
                'name': employee.name,
                'phone': employee.phone,
                'department': employee.department.name if employee.department else None,
                'group': employee.group.name if employee.group else None
            }

            # Ushlab qolingan avanslar
            deducted_advances = EmployeeAdvance.objects.filter(
                employee=employee,
                is_deducted=True
            )

            deducted_advances_data = []
            for advance in deducted_advances:
                deducted_advances_data.append({
                    'id': advance.id,
                    'amount': advance.amount,
                    'advance_date': advance.advance_date,
                    'target_payment_period': advance.target_payment_period,
                    'description': advance.description
                })

            return ApiResponse.success(
                "Xodimning oylik to'lovlari davrlari",
                {
                    'employee': employee_data,
                    'periods': periods,
                    'deducted_advances': deducted_advances_data,
                    'summary': {
                        'total_amount': sum(payment.amount for payment in salary_payments),
                        'payment_count': len(periods)
                    }
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Davrlarni olishda xatolik: {str(e)}")


class SalaryPaymentDetailView(APIView):
    """
    Oylik to'lovi tafsilotlari
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, payment_id):
        """
        Oylik to'lovi tafsilotlarini olish

        Path Parameter:
        - payment_id: Oylik to'lovi ID si
        """
        try:
            # Oylik to'lovini olish
            payment = get_object_or_404(SalaryPayment, id=payment_id)

            # Expense ma'lumotlarini olish
            expense = payment.expense
            expense_data = None
            if expense:
                expense_data = {
                    'id': expense.id,
                    'expense_type': expense.expense_type,
                    'amount': expense.amount,
                    'currency': expense.currency,
                    'uzs_equivalent': expense.uzs_equivalent,
                    'expense_date': expense.expense_date,
                    'income_source_id': expense.income_source_id if expense.income_source else None,
                    'created_by': expense.created_by.name if expense.created_by else None,
                    'created_at': expense.created_at
                }

            # OrderModel ma'lumotlarini olish
            order_model = payment.order_model
            order_model_data = None
            if order_model:
                model_name = order_model.model.name if order_model.model else "Nomsiz model"
                order_name = order_model.order.name if order_model.order else "Nomsiz buyurtma"

                order_model_data = {
                    'id': order_model.id,
                    'model_name': model_name,
                    'order_name': order_name,
                    'order_id': order_model.order_id if order_model.order else None
                }

            # Xodim ma'lumotlarini olish
            employee = payment.employee
            employee_data = {
                'id': employee.id,
                'name': employee.name,
                'phone': employee.phone,
                'department': employee.department.name if employee.department else None,
                'group': employee.group.name if employee.group else None
            }

            # Davr ma'lumotlari
            period_data = {}
            if payment.period_type == 'MONTHLY' and payment.month and payment.year:
                month_names = {
                    1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                    5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                    9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
                }
                month_name = month_names.get(payment.month, str(payment.month))
                period_data['name'] = f"{month_name} {payment.year}"
                period_data['type'] = 'MONTHLY'
                period_data['month'] = payment.month
                period_data['year'] = payment.year
            elif payment.period_type == 'CUSTOM' and payment.period_start and payment.period_end:
                period_data[
                    'name'] = f"{payment.period_start.strftime('%d.%m.%Y')} - {payment.period_end.strftime('%d.%m.%Y')}"
                period_data['type'] = 'CUSTOM'
                period_data['start'] = payment.period_start
                period_data['end'] = payment.period_end
            else:
                period_data['name'] = f"To'lov: {payment.payment_date.strftime('%d.%m.%Y')}"
                period_data['type'] = payment.period_type

            # Ushlab qolingan avanslar
            deducted_advances = EmployeeAdvance.objects.filter(
                employee=employee,
                is_deducted=True
            ).filter(
                Q(target_payment_period=f"{payment.month}/{payment.year}") if payment.month and payment.year else Q()
            )

            deducted_advances_data = []
            for advance in deducted_advances:
                deducted_advances_data.append({
                    'id': advance.id,
                    'amount': advance.amount,
                    'advance_date': advance.advance_date,
                    'target_payment_period': advance.target_payment_period,
                    'description': advance.description
                })

            # Natijani tayyorlash
            result = {
                'id': payment.id,
                'payment_type': payment.payment_type,
                'amount': payment.amount,
                'payment_date': payment.payment_date,
                'description': payment.description,
                'period': period_data,
                'employee': employee_data,
                'expense': expense_data,
                'order_model': order_model_data,
                'deducted_advances': deducted_advances_data,
                'created_by': payment.created_by.name if payment.created_by else None,
                'created_at': payment.created_at
            }

            return ApiResponse.success("Oylik to'lovi tafsilotlari", result)

        except Exception as e:
            return ApiResponse.error(f"Tafsilotlarni olishda xatolik: {str(e)}")


class SalaryPaymentsByDateView(APIView):
    """
    Ma'lum davrga to'g'ri keladigan oylik to'lovlari
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Ma'lum davrga to'g'ri keladigan oylik to'lovlarini olish

        Query Parameters:
        - start_date: Davr boshlanishi (format: YYYY-MM-DD)
        - end_date: Davr tugashi (format: YYYY-MM-DD)
        - month: Oy raqami (1-12)
        - year: Yil (masalan: 2023)
        - payment_type: To'lov turi (SALARY, BONUS, all) - default: all
        - group_by: Guruhlash turi (day, month, employee, none) - default: none
        """
        try:
            # Filter parametrlarini olish
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')
            month = request.query_params.get('month')
            year = request.query_params.get('year')
            payment_type = request.query_params.get('payment_type', 'all')
            group_by = request.query_params.get('group_by', 'none')

            # Kamida bitta vaqt parametri berilishi kerak
            if not any([start_date, end_date, month, year]):
                return ApiResponse.error(
                    "Kamida bitta vaqt parametri (start_date, end_date, month, year) berilishi kerak")

            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Oy va yil bo'yicha filtrlash
            if month and year:
                try:
                    month_int = int(month)
                    year_int = int(year)

                    if not (1 <= month_int <= 12):
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")

                    filters['month'] = month_int
                    filters['year'] = year_int

                except (ValueError, TypeError):
                    return ApiResponse.error("Oy va yil butun son formatida bo'lishi kerak")

            # Start date va end date bo'yicha filtrlash
            if start_date or end_date:
                if start_date:
                    try:
                        start_date_obj = datetime.strptime(start_date, '%Y-%m-%d').date()
                        filters['payment_date__date__gte'] = start_date_obj
                    except ValueError:
                        return ApiResponse.error("start_date formati noto'g'ri: YYYY-MM-DD bo'lishi kerak")

                if end_date:
                    try:
                        end_date_obj = datetime.strptime(end_date, '%Y-%m-%d').date()
                        filters['payment_date__date__lte'] = end_date_obj
                    except ValueError:
                        return ApiResponse.error("end_date formati noto'g'ri: YYYY-MM-DD bo'lishi kerak")

            # To'lov turi bo'yicha filtrlash
            if payment_type != 'all':
                filters['payment_type'] = payment_type

            # Oylik to'lovlarini olish
            salary_payments = SalaryPayment.objects.filter(**filters).select_related('employee',
                                                                                     'order_model').order_by(
                '-payment_date')

            # Guruhlash turini qo'llash
            if group_by == 'day':
                return self._group_by_day(salary_payments)
            elif group_by == 'month':
                return self._group_by_month(salary_payments)
            elif group_by == 'employee':
                return self._group_by_employee(salary_payments)
            else:
                return self._no_grouping(salary_payments)

        except Exception as e:
            return ApiResponse.error(f"Oylik to'lovlarini olishda xatolik: {str(e)}")

    def _no_grouping(self, salary_payments):
        """Oylik to'lovlarini guruhlashsiz qaytarish"""
        payment_data = []
        for payment in salary_payments:
            # Davr tavsifi
            period_desc = ""
            if payment.period_type == 'MONTHLY' and payment.month and payment.year:
                period_desc = f"{self._get_month_name(payment.month)} {payment.year}"
            elif payment.period_type == 'CUSTOM' and payment.period_start and payment.period_end:
                period_desc = f"{payment.period_start.strftime('%d.%m.%Y')} - {payment.period_end.strftime('%d.%m.%Y')}"
            else:
                period_desc = payment.payment_date.strftime('%d.%m.%Y')

            # OrderModel ma'lumotlari
            order_model_info = None
            if payment.order_model:
                order_model_info = {
                    'id': payment.order_model.id,
                    'name': payment.order_model.model.name if payment.order_model.model else "Nomsiz model",
                    'order_name': payment.order_model.order.name if payment.order_model.order else "Nomsiz buyurtma"
                }

            payment_data.append({
                'id': payment.id,
                'amount': payment.amount,
                'payment_date': payment.payment_date,
                'payment_type': payment.payment_type,
                'payment_type_display': 'Oylik' if payment.payment_type == 'SALARY' else 'Bonus',
                'period_description': period_desc,
                'employee': {
                    'id': payment.employee.id,
                    'name': payment.employee.name,
                    'department': payment.employee.department.name if payment.employee.department else None,
                    'group': payment.employee.group.name if payment.employee.group else None
                },
                'order_model': order_model_info,
                'description': payment.description,
                'created_by': payment.created_by.name if payment.created_by else None,
                'created_at': payment.created_at
            })

        # Umumiy statistika
        total_amount = sum(payment.amount for payment in salary_payments)

        return ApiResponse.success(
            "Oylik to'lovlari ro'yxati",
            {
                'payments': payment_data,
                'summary': {
                    'total_amount': total_amount,
                    'payment_count': len(payment_data),
                    'employee_count': len(set(payment.employee_id for payment in salary_payments))
                }
            }
        )

    def _group_by_day(self, salary_payments):
        """Oylik to'lovlarini kunlar bo'yicha guruhlash"""
        # Kunlar bo'yicha guruhlash
        days_data = {}

        # Oylik to'lovlarini kunlar bo'yicha guruhlash
        for payment in salary_payments:
            day_key = payment.payment_date.date().strftime('%Y-%m-%d')

            if day_key not in days_data:
                days_data[day_key] = {
                    'date': payment.payment_date.date(),
                    'day': payment.payment_date.day,
                    'month': payment.payment_date.month,
                    'year': payment.payment_date.year,
                    'month_name': self._get_month_name(payment.payment_date.month),
                    'payment_count': 0,
                    'total_amount': 0,
                    'employee_count': set(),
                    'payments': []
                }

            days_data[day_key]['payment_count'] += 1
            days_data[day_key]['total_amount'] += payment.amount
            days_data[day_key]['employee_count'].add(payment.employee_id)

            # OrderModel ma'lumotlari
            order_model_info = None
            if payment.order_model:
                order_model_info = {
                    'id': payment.order_model.id,
                    'name': payment.order_model.model.name if payment.order_model.model else "Nomsiz model",
                    'order_name': payment.order_model.order.name if payment.order_model.order else "Nomsiz buyurtma"
                }

            days_data[day_key]['payments'].append({
                'id': payment.id,
                'amount': payment.amount,
                'payment_date': payment.payment_date,
                'payment_type': payment.payment_type,
                'payment_type_display': 'Oylik' if payment.payment_type == 'SALARY' else 'Bonus',
                'employee': {
                    'id': payment.employee.id,
                    'name': payment.employee.name
                },
                'order_model': order_model_info,
                'description': payment.description
            })

        # Natijani ro'yxatga o'tkazish va kunlar bo'yicha saralash
        days_list = []
        for day_key, day_data in days_data.items():
            day_info = {
                'date': day_data['date'],
                'day': day_data['day'],
                'month': day_data['month'],
                'year': day_data['year'],
                'month_name': day_data['month_name'],
                'payment_count': day_data['payment_count'],
                'total_amount': day_data['total_amount'],
                'employee_count': len(day_data['employee_count']),
                'payments': day_data['payments']
            }
            days_list.append(day_info)

        # Kunlar bo'yicha saralash (eng yangi kundan boshlab)
        days_list = sorted(days_list, key=lambda x: x['date'], reverse=True)

        # Umumiy statistika
        total_amount = sum(payment.amount for payment in salary_payments)
        unique_employees = len(set(payment.employee_id for payment in salary_payments))

        return ApiResponse.success(
            "Kunlar bo'yicha oylik to'lovlari",
            {
                'days': days_list,
                'summary': {
                    'total_amount': total_amount,
                    'payment_count': len(salary_payments),
                    'employee_count': unique_employees,
                    'day_count': len(days_list)
                }
            }
        )

    def _group_by_month(self, salary_payments):
        """Oylik to'lovlarini oylar bo'yicha guruhlash"""
        # Oylar bo'yicha guruhlash
        months_data = {}

        # Oylik to'lovlarini oylar bo'yicha guruhlash
        for payment in salary_payments:
            month_key = f"{payment.payment_date.year}-{payment.payment_date.month:02d}"

            if month_key not in months_data:
                months_data[month_key] = {
                    'month': payment.payment_date.month,
                    'year': payment.payment_date.year,
                    'month_name': self._get_month_name(payment.payment_date.month),
                    'payment_count': 0,
                    'total_amount': 0,
                    'employee_count': set()
                }

            months_data[month_key]['payment_count'] += 1
            months_data[month_key]['total_amount'] += payment.amount
            months_data[month_key]['employee_count'].add(payment.employee_id)

        # Natijani ro'yxatga o'tkazish va oylar bo'yicha saralash
        months_list = []
        for month_key, month_data in months_data.items():
            month_info = {
                'month': month_data['month'],
                'year': month_data['year'],
                'month_name': month_data['month_name'],
                'period': f"{month_data['month_name']} {month_data['year']}",
                'period_key': month_key,
                'payment_count': month_data['payment_count'],
                'total_amount': month_data['total_amount'],
                'employee_count': len(month_data['employee_count'])
            }
            months_list.append(month_info)

        # Oylar bo'yicha saralash (eng yangi oydan boshlab)
        months_list = sorted(months_list, key=lambda x: (x['year'], x['month']), reverse=True)

        # Umumiy statistika
        total_amount = sum(payment.amount for payment in salary_payments)
        unique_employees = len(set(payment.employee_id for payment in salary_payments))

        return ApiResponse.success(
            "Oylar bo'yicha oylik to'lovlari",
            {
                'months': months_list,
                'summary': {
                    'total_amount': total_amount,
                    'payment_count': len(salary_payments),
                    'employee_count': unique_employees,
                    'month_count': len(months_list)
                }
            }
        )

    def _group_by_employee(self, salary_payments):
        """Oylik to'lovlarini xodimlar bo'yicha guruhlash"""
        # Xodimlar bo'yicha guruhlash
        employees_data = {}

        # Oylik to'lovlarini xodimlar bo'yicha guruhlash
        for payment in salary_payments:
            employee_key = str(payment.employee.id)

            if employee_key not in employees_data:
                employees_data[employee_key] = {
                    'employee_id': payment.employee.id,
                    'employee_name': payment.employee.name,
                    'department': payment.employee.department.name if payment.employee.department else None,
                    'group': payment.employee.group.name if payment.employee.group else None,
                    'payment_count': 0,
                    'total_amount': 0,
                    'payments': []
                }

            employees_data[employee_key]['payment_count'] += 1
            employees_data[employee_key]['total_amount'] += payment.amount

            # Davr tavsifi
            period_desc = ""
            if payment.period_type == 'MONTHLY' and payment.month and payment.year:
                period_desc = f"{self._get_month_name(payment.month)} {payment.year}"
            elif payment.period_type == 'CUSTOM' and payment.period_start and payment.period_end:
                period_desc = f"{payment.period_start.strftime('%d.%m.%Y')} - {payment.period_end.strftime('%d.%m.%Y')}"
            else:
                period_desc = payment.payment_date.strftime('%d.%m.%Y')

            employees_data[employee_key]['payments'].append({
                'id': payment.id,
                'amount': payment.amount,
                'payment_date': payment.payment_date,
                'payment_type': payment.payment_type,
                'payment_type_display': 'Oylik' if payment.payment_type == 'SALARY' else 'Bonus',
                'period_description': period_desc,
                'description': payment.description
            })

        # Natijani ro'yxatga o'tkazish va xodim nomi bo'yicha saralash
        employees_list = list(employees_data.values())

        # Xodimlar nomi bo'yicha saralash
        employees_list = sorted(employees_list, key=lambda x: x['employee_name'])

        # Umumiy statistika
        total_amount = sum(payment.amount for payment in salary_payments)

        return ApiResponse.success(
            "Xodimlar bo'yicha oylik to'lovlari",
            {
                'employees': employees_list,
                'summary': {
                    'total_amount': total_amount,
                    'payment_count': len(salary_payments),
                    'employee_count': len(employees_list)
                }
            }
        )

    def _get_month_name(self, month):
        """Oy raqamidan oy nomini olish"""
        month_names = {
            1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
            5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
            9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
        }
        return month_names.get(month, str(month))


class SalaryPaymentSummaryByDateView(APIView):
    """
    Oylik to'lovlari sanalar bo'yicha umumiy ro'yxati

    Bu view har bir sanada nechta xodimga qancha oylik berilganini
    umumiy ko'rinishda qaytaradi.
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Oylik to'lovlari umumiy ma'lumotlarini sanalar bo'yicha olish

        Query Parameters:
        - year: Yil bo'yicha filtrlash (masalan: 2023)
        - month: Oy bo'yicha filtrlash (1-12)
        - payment_type: To'lov turi bo'yicha filtrlash (SALARY, BONUS, all)
        """
        try:
            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Yil bo'yicha filtrlash
            year = request.query_params.get('year')
            if year:
                try:
                    year_int = int(year)
                    filters['payment_date__year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # Oy bo'yicha filtrlash
            month = request.query_params.get('month')
            if month:
                try:
                    month_int = int(month)
                    if not (1 <= month_int <= 12):
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")
                    filters['payment_date__month'] = month_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Oy butun son formatida bo'lishi kerak")

            # To'lov turi bo'yicha filtrlash
            payment_type = request.query_params.get('payment_type', 'all')
            if payment_type != 'all':
                filters['payment_type'] = payment_type

            # Har bir sana uchun ma'lumotlarni guruhlash
            date_summaries = SalaryPayment.objects.filter(**filters).annotate(
                date=TruncDate('payment_date')
            ).values('date').annotate(
                employee_count=Count('employee', distinct=True),
                payment_count=Count('id'),
                total_amount=Sum('amount')
            ).order_by('-date')

            # Oy nomlari
            month_names = {
                1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
            }

            # Natijani tayyorlash
            results = []
            for item in date_summaries:
                date_obj = item['date']

                results.append({
                    'date': date_obj,
                    'date_formatted': date_obj.strftime('%d.%m.%Y'),
                    'day': date_obj.day,
                    'month': date_obj.month,
                    'month_name': month_names.get(date_obj.month, str(date_obj.month)),
                    'year': date_obj.year,
                    'day_of_week': date_obj.weekday(),  # 0=Dushanba, 6=Yakshanba
                    'employee_count': item['employee_count'],
                    'payment_count': item['payment_count'],
                    'total_amount': item['total_amount'],
                })

            # Umumiy statistika
            total_amount = sum(item['total_amount'] for item in date_summaries)
            unique_employees = SalaryPayment.objects.filter(**filters).values('employee').distinct().count()

            return ApiResponse.success(
                "Oylik to'lovlari sanalar bo'yicha umumiy ro'yxati",
                {
                    'dates': results,
                    'summary': {
                        'total_amount': total_amount,
                        'date_count': len(results),
                        'unique_employee_count': unique_employees,
                        'total_payment_count': sum(item['payment_count'] for item in date_summaries)
                    }
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Oylik to'lovlari umumiy ma'lumotlarini olishda xatolik: {str(e)}")


class SalaryPaymentSummaryByMonthView(APIView):
    """
    Oylik to'lovlari oylar bo'yicha umumiy ro'yxati

    Bu view har bir oyda nechta xodimga qancha oylik berilganini
    umumiy ko'rinishda qaytaradi.
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Oylik to'lovlari umumiy ma'lumotlarini oylar bo'yicha olish

        Query Parameters:
        - year: Yil bo'yicha filtrlash (masalan: 2023)
        - payment_type: To'lov turi bo'yicha filtrlash (SALARY, BONUS, all)
        """
        try:
            # Filtrlar
            filters = {}

            # Branch ID ni olish va filtrlarga qo'shish
            branch_id = getattr(request, 'branch_id', None)
            if branch_id:
                filters['employee__branch_id'] = branch_id

            # Yil bo'yicha filtrlash
            year = request.query_params.get('year')
            if year:
                try:
                    year_int = int(year)
                    filters['payment_date__year'] = year_int
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")

            # To'lov turi bo'yicha filtrlash
            payment_type = request.query_params.get('payment_type', 'all')
            if payment_type != 'all':
                filters['payment_type'] = payment_type

            # Har bir oy uchun ma'lumotlarni guruhlash
            month_summaries = SalaryPayment.objects.filter(**filters).values(
                'payment_date__year', 'payment_date__month'
            ).annotate(
                employee_count=Count('employee', distinct=True),
                payment_count=Count('id'),
                total_amount=Sum('amount')
            ).order_by('-payment_date__year', '-payment_date__month')

            # Oy nomlari
            month_names = {
                1: 'Yanvar', 2: 'Fevral', 3: 'Mart', 4: 'Aprel',
                5: 'May', 6: 'Iyun', 7: 'Iyul', 8: 'Avgust',
                9: 'Sentabr', 10: 'Oktabr', 11: 'Noyabr', 12: 'Dekabr'
            }

            # Natijani tayyorlash
            results = []
            for item in month_summaries:
                year = item['payment_date__year']
                month = item['payment_date__month']

                results.append({
                    'year': year,
                    'month': month,
                    'month_name': month_names.get(month, str(month)),
                    'period': f"{month_names.get(month, str(month))} {year}",
                    'period_key': f"{year}-{month:02d}",
                    'employee_count': item['employee_count'],
                    'payment_count': item['payment_count'],
                    'total_amount': item['total_amount'],
                })

            # Umumiy statistika
            total_amount = sum(item['total_amount'] for item in month_summaries)
            unique_employees = SalaryPayment.objects.filter(**filters).values('employee').distinct().count()

            return ApiResponse.success(
                "Oylik to'lovlari oylar bo'yicha umumiy ro'yxati",
                {
                    'months': results,
                    'summary': {
                        'total_amount': total_amount,
                        'month_count': len(results),
                        'unique_employee_count': unique_employees,
                        'total_payment_count': sum(item['payment_count'] for item in month_summaries)
                    }
                }
            )

        except Exception as e:
            return ApiResponse.error(f"Oylik to'lovlari umumiy ma'lumotlarini olishda xatolik: {str(e)}")


class EmployeeFinancialDetailsView(APIView):
    """
    Xodimning hamma moliyaviy ma'lumotlari - oylik, avans, qarz, bonus

    Bu view xodimning barcha moliyaviy ma'lumotlarini bitta so'rovda qaytaradi.
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, employee_id):
        """
        Xodimning barcha moliyaviy ma'lumotlarini olish

        Path Parameter:
        - employee_id: Xodim ID si

        Query Parameters:
        - year: Yil bo'yicha filtrlash (masalan: 2023)
        - month: Oy bo'yicha filtrlash (1-12)
        - period: Davr ('3m' - oxirgi 3 oy, '6m' - oxirgi 6 oy, '1y' - oxirgi yil, 'all' - hamma)
        """
        try:
            # Xodimni olish
            employee = get_object_or_404(Employees, id=employee_id)

            # Filtr parametrlarini olish
            year = request.query_params.get('year')
            month = request.query_params.get('month')
            period = request.query_params.get('period', 'all')

            # Vaqt davri filtrini hisoblash
            now = timezone.now()
            start_date = None

            if year and month:
                try:
                    year_int = int(year)
                    month_int = int(month)
                    if 1 <= month_int <= 12:
                        # Agar oy va yil berilgan bo'lsa, shu oyning boshidan oxirigacha
                        if month_int == 12:
                            next_year = year_int + 1
                            next_month = 1
                        else:
                            next_year = year_int
                            next_month = month_int + 1

                        start_date = datetime(year_int, month_int, 1).date()
                        end_date = datetime(next_year, next_month, 1).date()
                    else:
                        return ApiResponse.error("Oy 1 dan 12 gacha bo'lgan butun son bo'lishi kerak")
                except (ValueError, TypeError):
                    return ApiResponse.error("Oy va yil butun son formatida bo'lishi kerak")
            elif year:
                try:
                    year_int = int(year)
                    # Agar faqat yil berilgan bo'lsa, shu yilning boshidan oxirigacha
                    start_date = datetime(year_int, 1, 1).date()
                    end_date = datetime(year_int + 1, 1, 1).date()
                except (ValueError, TypeError):
                    return ApiResponse.error("Yil butun son formatida bo'lishi kerak")
            elif period != 'all':
                # Agar davr berilgan bo'lsa (3m, 6m, 1y)
                if period == '3m':
                    start_date = (now - timezone.timedelta(days=90)).date()
                elif period == '6m':
                    start_date = (now - timezone.timedelta(days=180)).date()
                elif period == '1y':
                    start_date = (now - timezone.timedelta(days=365)).date()

                end_date = now.date()
            else:
                # Barcha ma'lumotlar
                start_date = None
                end_date = None

            # XODIM UMUMIY MA'LUMOTLARI

            # Xodim balansi
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )

            # Xodim umumiy ma'lumotlari
            employee_data = {
                'id': employee.id,
                'name': employee.name,
                'phone': employee.phone,
                'birthday': employee.birthday,
                'hiring_date': employee.hiring_date,
                'address': employee.address,
                'status': employee.status,
                'type': employee.type,
                'payment_type': employee.payment_type,
                'department': employee.department.name if employee.department else None,
                'group': employee.group.name if employee.group else None,
                'balance': {
                    'total_earned': employee_balance.total_earned,
                    'total_paid': employee_balance.total_paid,
                    'current_balance': employee_balance.current_balance,
                    'last_updated': employee_balance.last_updated,
                }
            }

            # OYLIKLAR

            # Oyliklar filtri
            salary_filters = {'employee': employee}
            if start_date:
                salary_filters['payment_date__date__gte'] = start_date
            if end_date:
                salary_filters['payment_date__date__lt'] = end_date

            # Oyliklar
            salary_payments = SalaryPayment.objects.filter(
                **salary_filters,
                payment_type='SALARY'
            ).order_by('-payment_date')

            # Bonuslar
            bonus_payments = SalaryPayment.objects.filter(
                **salary_filters,
                payment_type='BONUS'
            ).order_by('-payment_date')

            # AVANSLAR

            # Avanslar filtri
            advance_filters = {'employee': employee}
            if start_date:
                advance_filters['advance_date__date__gte'] = start_date
            if end_date:
                advance_filters['advance_date__date__lt'] = end_date

            # Avanslar
            advances = EmployeeAdvance.objects.filter(**advance_filters).order_by('-advance_date')

            # QARZLAR

            # Qarzlar filtri
            loan_filters = {'employee': employee}
            if start_date:
                loan_filters['loan_date__date__gte'] = start_date
            if end_date:
                loan_filters['loan_date__date__lt'] = end_date

            # Qarzlar
            loans = EmployeeLoan.objects.filter(**loan_filters).order_by('-loan_date')

            # Aktiv qarzlar (to'lanmagan)
            active_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            ).order_by('-loan_date')

            # Qarz to'lovlari (shu davr uchun)
            loan_repayment_filters = {'loan__employee': employee}
            if start_date:
                loan_repayment_filters['payment_date__date__gte'] = start_date
            if end_date:
                loan_repayment_filters['payment_date__date__lt'] = end_date

            loan_repayments = LoanRepayment.objects.filter(**loan_repayment_filters).order_by('-payment_date')

            # DAVOMAT MA'LUMOTLARI

            # Davomat filtri
            attendance_filters = {'employee': employee}
            if start_date:
                attendance_filters['date__gte'] = start_date
            if end_date:
                attendance_filters['date__lt'] = end_date

            # Davomat
            attendance = Attendance.objects.filter(**attendance_filters).order_by('-date')

            # Davomat statistikasi
            attendance_stats = {
                'present_days': attendance.filter(status='PRESENT').count(),
                'absent_days': attendance.filter(status='ABSENT').count(),
                'late_days': attendance.filter(status='LATE').count(),
                'overtime_days': attendance.filter(status='OVERTIME').count(),
                'total_days': attendance.count()
            }

            # HISOBLANADIGAN OYLIK MA'LUMOTLARI

            # Kunlik maoshlar filtri (bu haqiqiy hisoblanadigan oyliklar)
            daily_salary_filters = {'employee': employee}
            if start_date:
                daily_salary_filters['date__gte'] = start_date
            if end_date:
                daily_salary_filters['date__lt'] = end_date

            # Kunlik maoshlar
            daily_salaries = Salary.objects.filter(**daily_salary_filters).order_by('-date')

            # UMUMIY STATISTIKA

            # Oylik va bonus statistikasi
            salary_stats = {
                'salary_count': salary_payments.count(),
                'salary_total': salary_payments.aggregate(total=Sum('amount'))['total'] or 0,
                'bonus_count': bonus_payments.count(),
                'bonus_total': bonus_payments.aggregate(total=Sum('amount'))['total'] or 0,
                'payment_count': salary_payments.count() + bonus_payments.count(),
                'payment_total': (salary_payments.aggregate(total=Sum('amount'))['total'] or 0) +
                                 (bonus_payments.aggregate(total=Sum('amount'))['total'] or 0)
            }

            # Avans statistikasi
            advance_stats = {
                'advance_count': advances.count(),
                'advance_total': advances.aggregate(total=Sum('amount'))['total'] or 0,
                'active_count': advances.filter(is_deducted=False).count(),
                'active_total': advances.filter(is_deducted=False).aggregate(total=Sum('amount'))['total'] or 0,
                'deducted_count': advances.filter(is_deducted=True).count(),
                'deducted_total': advances.filter(is_deducted=True).aggregate(total=Sum('amount'))['total'] or 0
            }

            # Qarz statistikasi
            loan_stats = {
                'loan_count': loans.count(),
                'loan_total': loans.aggregate(total=Sum('amount'))['total'] or 0,
                'active_loan_count': active_loans.count(),
                'active_loan_total': active_loans.aggregate(total=Sum('remaining_amount'))['total'] or 0,
                'repayment_count': loan_repayments.count(),
                'repayment_total': loan_repayments.aggregate(total=Sum('amount'))['total'] or 0
            }

            # Kunlik maosh statistikasi
            daily_salary_stats = {
                'count': daily_salaries.count(),
                'total': daily_salaries.aggregate(total=Sum('amount'))['total'] or 0
            }

            # NATIJANI TAYYORLASH

            # To'lovlar ro'yxati
            salary_data = SalaryPaymentSerializer(salary_payments, many=True).data
            bonus_data = SalaryPaymentSerializer(bonus_payments, many=True).data
            advance_data = EmployeeAdvanceSerializer(advances, many=True).data
            loan_data = EmployeeLoanSerializer(loans, many=True).data
            active_loan_data = EmployeeLoanSerializer(active_loans, many=True).data
            loan_repayment_data = LoanRepaymentSerializer(loan_repayments, many=True).data

            # Natija
            result = {
                'employee': employee_data,
                'filter_info': {
                    'start_date': start_date.strftime('%Y-%m-%d') if start_date else None,
                    'end_date': end_date.strftime('%Y-%m-%d') if end_date else None,
                    'period': period if period != 'all' else 'Barcha'
                },
                'payments': {
                    'salaries': salary_data,
                    'bonuses': bonus_data,
                    'stats': salary_stats
                },
                'advances': {
                    'all': advance_data,
                    'stats': advance_stats
                },
                'loans': {
                    'all': loan_data,
                    'active': active_loan_data,
                    'repayments': loan_repayment_data,
                    'stats': loan_stats
                },
                'attendance': {
                    'stats': attendance_stats
                },
                'daily_salaries': {
                    'stats': daily_salary_stats
                }
            }

            return ApiResponse.success(f"{employee.name} - moliyaviy ma'lumotlar", result)

        except Exception as e:
            return ApiResponse.error(f"Ma'lumotlarni olishda xatolik: {str(e)}")