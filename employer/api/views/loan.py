from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.loan import LoanRepaymentSerializer
from employer.api.serializer.salary import EmployeeLoanSerializer
from employer.models.mdoels2 import OrderModels
from employer.models.models import Attendance, Employees, Branch
from employer.models.salary import EmployeeBalance, EmployeeLoan, Salary, SalaryPayment, Income, Expense, LoanRepayment, \
    OrderModelSalaryPayment


class EmployeeLoanView(APIView):
    """
    Xodimlarga qarz berish uchun API
    """
    permission_classes = [OnlyCeo]  # CEO ruxsati bilan
    authentication_classes = [PHPJWTAuthentication]

    def _check_employee_reliability(self, employee):
        """
        Xodimning ishonchliligi va to'lov qobiliyatini tekshirish

        Bu funksiya xodimga qarz berilishidan oldin uning ishonchliligi va qarz to'lash
        qobiliyatini baholaydi. Baholash quyidagi mezonlar asosida amalga oshiriladi:

        1. Davomat - oxirgi 3 oyda ishga kelgan kunlar soni
        2. Mavjud qarzlar - faol qarzlar summasi
        3. O'rtacha oylik daromad - oxirgi 3 oyda ishlagan summasi
        4. Oldingi qarzlar tarixi - to'langan qarzlar soni

        Natijada 0 dan 6 gacha bo'lgan ball qaytariladi (6 - eng ishonchli)
        """
        # Bugungi sana va 3 oy oldingi sanani hisoblash
        today = timezone.now().date()
        three_months_ago = today - timedelta(days=90)

        # Mavjud faol qarzlarni aniqlash
        active_loans = EmployeeLoan.objects.filter(
            employee=employee,
            status__in=['ACTIVE', 'PARTIALLY_PAID']
        )

        # Mavjud qarzlar summasi
        total_active_loans = sum(loan.remaining_amount for loan in active_loans)

        # Xodim balansini olish
        employee_balance, created = EmployeeBalance.objects.get_or_create(
            employee=employee,
            defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
        )

        # Davomat bo'yicha kelgan kunlari
        attendance_present_days = Attendance.objects.filter(
            employee=employee,
            date__gte=three_months_ago,
            status='PRESENT'
        ).count()

        # Oxirgi 3 oyda qilgan ishlari va olgan maoshlari
        salaries = Salary.objects.filter(
            employee=employee,
            date__gte=three_months_ago
        )

        payments = SalaryPayment.objects.filter(
            employee=employee,
            payment_date__gte=three_months_ago,
        )

        # O'rtacha oylik daromad (3 oylik umumiy / 3)
        total_earned = sum(salary.amount for salary in salaries)
        avg_monthly_income = total_earned / 3 if total_earned > 0 else 0

        # O'rtacha oylik to'lov (3 oylik umumiy / 3)
        total_paid = sum(payment.amount for payment in payments)
        avg_monthly_payment = total_paid / 3 if total_paid > 0 else 0

        # Xodimning ishonchliligi va to'lov qobiliyatini baholash
        reliability_score = 0

        # 1. Davomat yaxshi bo'lsa (+2 ball)
        if attendance_present_days >= 60:  # 3 oyda 60+ kun kelgan
            reliability_score += 2
        elif attendance_present_days >= 45:  # 3 oyda 45+ kun kelgan
            reliability_score += 1

        # 2. O'rtacha oylik daromad mavjud qarzlardan kamida 3 barobar ko'p bo'lsa (+2 ball)
        if avg_monthly_income > 0 and (avg_monthly_income >= total_active_loans * 3):
            reliability_score += 2
        elif avg_monthly_income > 0 and (avg_monthly_income >= total_active_loans * 2):
            reliability_score += 1

        # 3. Oldingi qarzlarni o'z vaqtida to'lagan bo'lsa (+2 ball)
        paid_loans = EmployeeLoan.objects.filter(
            employee=employee,
            status='PAID'
        ).count()

        if paid_loans >= 3:
            reliability_score += 2
        elif paid_loans >= 1:
            reliability_score += 1

        # Ishonchlilik bahosi va qo'shimcha ma'lumotlar
        return {
            'reliability_score': reliability_score,
            'active_loans': total_active_loans,
            'avg_monthly_income': avg_monthly_income,
            'avg_monthly_payment': avg_monthly_payment,
            'attendance_present_days': attendance_present_days,
            'paid_loans': paid_loans
        }

    @transaction.atomic
    def post(self, request):
        """
        Xodimga qarz berish

        Request Body:
        {
            "employee_id": 123,          # Xodim ID
            "amount": 1000000,           # Qarz summasi
            "due_date": "2023-12-31",    # Qaytarish sanasi (ixtiyoriy)
            "repayment_method": "SALARY_DEDUCTION",  # SALARY_DEDUCTION yoki CASH_PAYMENT
            "income_id": 456,            # Qarz manbasi (kirim ID)
            "currency": "UZS",           # Valyuta turi (UZS yoki USD)
            "exchange_rate": 12000,      # Valyuta kursi (dollar uchun)
            "description": "Uy ta'mirlash uchun qarz",
            "check_reliability": true    # Xodim ishonchliligini tekshirish (ixtiyoriy)
        }
        """
        # Tranzaksiyani boshlash - barcha operatsiyalar yoki to'liq amalga oshiriladi, yoki umuman amalga oshirilmaydi
        sid = transaction.savepoint()

        try:
            # Request dan ma'lumotlarni olish
            employee_id = request.data.get('employee_id')
            amount = request.data.get('amount')
            due_date = request.data.get('due_date')
            repayment_method = request.data.get('repayment_method', 'CASH_PAYMENT')
            income_id = request.data.get('income_id')
            currency = request.data.get('currency', 'UZS')
            exchange_rate = request.data.get('exchange_rate')
            description = request.data.get('description', '')
            check_reliability = request.data.get('check_reliability', True)

            # Majburiy maydonlarni tekshirish
            if not employee_id or not amount or not income_id:
                return ApiResponse.error("employee_id, amount va income_id majburiy")

            # Valyuta tekshirish (faqat UZS yoki USD)
            if currency not in ['UZS', 'USD']:
                return ApiResponse.error("currency UZS yoki USD bo'lishi kerak")

            # Dollar kursi berilgan bo'lishi kerak agar valyuta USD bo'lsa
            if currency == 'USD' and not exchange_rate:
                return ApiResponse.error("USD valyutasi uchun exchange_rate majburiy")

            # Xodim va mablag' manbasi mavjudligini tekshirish
            employee = get_object_or_404(Employees, id=employee_id)
            income = get_object_or_404(Income, id=income_id)
            created_by = request.user.employee

            # Summa formati to'g'ri ekanligini tekshirish
            try:
                amount = float(amount)
                if amount <= 0:
                    return ApiResponse.error(f"Noto'g'ri summa: {amount}")
            except (ValueError, TypeError):
                return ApiResponse.error("Summa son formatida bo'lishi kerak")

            # Dollar kursi formati to'g'ri ekanligini tekshirish
            if currency == 'USD':
                try:
                    exchange_rate = float(exchange_rate)
                    if exchange_rate <= 0:
                        return ApiResponse.error(f"Noto'g'ri valyuta kursi: {exchange_rate}")
                except (ValueError, TypeError):
                    return ApiResponse.error("Valyuta kursi son formatida bo'lishi kerak")

            # So'mdagi ekvivalentni hisoblash
            uzs_equivalent = amount
            if currency == 'USD':
                uzs_equivalent = amount * exchange_rate

            # Mablag' manbasi yetarli ekanligini tekshirish
            if income.remaining_amount < uzs_equivalent:
                transaction.savepoint_rollback(sid)
                return ApiResponse.error(
                    f"Mablag' manbasida yetarli pul yo'q: Mavjud {income.remaining_amount}, Kerak {uzs_equivalent}"
                )

            # Due date formati to'g'ri ekanligini tekshirish
            if due_date:
                try:
                    due_date = datetime.strptime(due_date, '%Y-%m-%d').date()
                except ValueError:
                    return ApiResponse.error("Qaytarish sanasi formati noto'g'ri. Format: YYYY-MM-DD")

                # Qaytarish sanasi bugundan keyin bo'lishi kerak
                if due_date <= timezone.now().date():
                    return ApiResponse.error("Qaytarish sanasi bugundan keyin bo'lishi kerak")

            # Xodim ishonchliligi va to'lov qobiliyatini tekshirish (agar kerak bo'lsa)
            if check_reliability:
                reliability_check = self._check_employee_reliability(employee)

                # Ishonchlilik bahosi past bo'lsa (0-6 balldan 3 dan past), qarz berishni rad etish
                if reliability_check['reliability_score'] < 3:
                    transaction.savepoint_rollback(sid)
                    return ApiResponse.error(
                        "Xodimga qarz berish rad etildi. Sabablar: past ishonchlilik ko'rsatkichi. "
                        f"Ball: {reliability_check['reliability_score']}/6. "
                        f"Faol qarzlar: {reliability_check['active_loans']}. "
                        f"O'rtacha oylik daromad: {reliability_check['avg_monthly_income']}.",
                        data=reliability_check
                    )

            # Xarajat yaratish
            expense = Expense.objects.create(
                expense_type='LOAN',
                amount=amount,
                currency=currency,
                uzs_equivalent=uzs_equivalent,
                exchange_rate=exchange_rate if currency == 'USD' else None,
                branch=employee.branch,
                income_source=income,
                recipient_employee=employee,
                expense_date=timezone.now().date(),
                description=description,
                created_by=created_by
            )

            # Qarz yozuvini yaratish
            loan = EmployeeLoan.objects.create(
                employee=employee,
                amount=amount,
                status='ACTIVE',
                repayment_method=repayment_method,
                expense=expense,
                loan_date=timezone.now(),
                due_date=due_date,
                description=description,
                paid_amount=0,
                remaining_amount=amount,
                created_by=created_by
            )

            # Mablag' manbasi qolgan miqdorini yangilash
            income.update_remaining_amount()

            # Xodim balansini yangilash
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )
            employee_balance.update_balance()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success(
                "Qarz muvaffaqiyatli yaratildi",
                EmployeeLoanSerializer(loan).data,
                201
            )

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarz yaratishda xatolik: {str(e)}")


class LoanRepaymentView(APIView):
    """
    Xodim qarzini qaytarish uchun API
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request):
        """
        Xodim qarzini qaytarish

        Ushbu API xodim tomonidan qarzni qaytarish jarayonini amalga oshiradi.
        Qaytarish ikki usulda amalga oshirilishi mumkin:

        1. CASH_PAYMENT - xodim qarzni naqd pul bilan qaytarishi
           Bu holatda yangi Income (kirim) yaratiladi

        2. SALARY_DEDUCTION - qarz xodimning oyligidan ushlab qolinadi
           Bu holatda qarz OrderModel balansidan to'lanadi, lekin Income balansidan emas

        Request Body:
        {
            "loan_id": 123,              # Qarz ID
            "amount": 500000,            # Qaytarilayotgan summa
            "payment_type": "CASH_PAYMENT",  # CASH_PAYMENT yoki SALARY_DEDUCTION

            # CASH_PAYMENT uchun qo'shimcha maydonlar
            "branch_id": 1,              # Filial ID (CASH_PAYMENT uchun)
            "exchange_rate": 12000,      # Valyuta kursi (faqat valyuta USD bo'lganda)

            # SALARY_DEDUCTION uchun qo'shimcha maydonlar
            "order_model_id": 78,        # OrderModel ID (SALARY_DEDUCTION uchun)
            "income_id": 45,             # Income ID (SALARY_DEDUCTION uchun)

            "description": "Qarz qaytarish"
        }
        """
        # Tranzaksiyani boshlash
        sid = transaction.savepoint()

        try:
            # Ma'lumotlarni olish
            loan_id = request.data.get('loan_id')
            amount = request.data.get('amount')
            payment_type = request.data.get('payment_type', 'CASH_PAYMENT')
            description = request.data.get('description', 'Qarz qaytarish')

            # Majburiy maydonlarni tekshirish
            if not loan_id or not amount:
                return ApiResponse.error("loan_id va amount majburiy")

            # Qarz mavjudligini tekshirish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)
            created_by = request.user.employee
            employee = loan.employee

            # Qarz uchun xarajat yozuvini olish (qarzni olgan paytdagi)
            original_expense = loan.expense
            original_currency = original_expense.currency

            # Summa formati to'g'ri ekanligini tekshirish
            try:
                amount = float(amount)
                if amount <= 0:
                    return ApiResponse.error(f"Noto'g'ri summa: {amount}")
            except (ValueError, TypeError):
                return ApiResponse.error("Summa son formatida bo'lishi kerak")

            # Qaytarilayotgan summa qolgan qarzdan ko'p emasligini tekshirish
            if amount > loan.remaining_amount:
                return ApiResponse.error(
                    f"Qaytarilayotgan summa ({amount}) qolgan qarzdan ({loan.remaining_amount}) ko'p"
                )

            # To'lov turiga qarab amallarni bajarish
            if payment_type == 'CASH_PAYMENT':
                # CASH_PAYMENT - Xodim naqd pul bilan qarzni qaytaradi
                # Bu holatda yangi Income (kirim) yaratiladi

                # Qo'shimcha maydonlarni tekshirish
                branch_id = request.branch_id
                exchange_rate = request.data.get('exchange_rate')

                if not branch_id:
                    return ApiResponse.error("CASH_PAYMENT uchun branch_id majburiy")

                # Filial mavjudligini tekshirish
                branch = get_object_or_404(Branch, id=branch_id)

                # Qarz olish va qaytarish valyutasi bir xil bo'lishi kerak
                currency = original_currency

                # Dollar to'lovi uchun valyuta kursini tekshirish
                if currency == 'USD' and not exchange_rate:
                    return ApiResponse.error("USD to'lovi uchun exchange_rate majburiy")

                # Exchange rate formati to'g'ri ekanligini tekshirish
                if currency == 'USD':
                    try:
                        exchange_rate = float(exchange_rate)
                        if exchange_rate <= 0:
                            return ApiResponse.error(f"Noto'g'ri valyuta kursi: {exchange_rate}")
                    except (ValueError, TypeError):
                        return ApiResponse.error("Valyuta kursi son formatida bo'lishi kerak")

                # So'mdagi ekvivalentni hisoblash
                uzs_equivalent = amount
                if currency == 'USD':
                    uzs_equivalent = amount * exchange_rate

                # Kirim yaratish (xodim qarzni qaytarganda kassa uchun kirim bo'ladi)
                income = Income.objects.create(
                    income_type='DEBT_PAYMENT',  # Qarz qaytarish
                    amount=amount,
                    currency=currency,
                    uzs_equivalent=uzs_equivalent,
                    exchange_rate=exchange_rate if currency == 'USD' else None,
                    branch=branch,
                    income_date=timezone.now().date(),
                    description=f"{employee.name} tomonidan qarz qaytarish: {amount} {currency}. {description}",
                    reference_number=f"DEBT-{timezone.now().strftime('%Y%m%d')}-{loan.id}",
                    remaining_amount=uzs_equivalent,  # Yangi kirim to'liq foydalanish uchun mavjud
                    is_fully_spent=False,
                    created_by=created_by,
                    updated_by=created_by
                )

                # Qarz to'lovini yaratish
                repayment = LoanRepayment.objects.create(
                    loan=loan,
                    amount=amount,
                    payment_type='CASH_PAYMENT',
                    payment_date=timezone.now(),
                    description=description,
                    income=income,  # Yangi yaratilgan kirimni bog'lash
                    created_by=created_by
                )

            else:  # payment_type == 'SALARY_DEDUCTION'
                # SALARY_DEDUCTION - Qarz xodimning oyligidan ushlab qolinadi
                # Bu holatda qarz OrderModel balansidan to'lanadi, lekin Income balansidan emas

                # Qo'shimcha maydonlarni tekshirish
                order_model_id = request.data.get('order_model_id')
                income_id = request.data.get('income_id')

                if not order_model_id or not income_id:
                    return ApiResponse.error("SALARY_DEDUCTION uchun order_model_id va income_id majburiy")

                # OrderModel va Income mavjudligini tekshirish
                order_model = get_object_or_404(OrderModels, id=order_model_id)
                income = get_object_or_404(Income, id=income_id)

                # OrderModel balansini tekshirish
                used_amount = \
                    OrderModelSalaryPayment.objects.filter(order_model=order_model).aggregate(total=Sum('amount'))[
                        'total']
                quantity = order_model.order.quantity
                budget = float(quantity) * float(order_model.rasxod)
                remaining_balance = budget - used_amount
                # OrderModel balansida yetarli mablag' borligini tekshirish
                if remaining_balance < amount:
                    return ApiResponse.error(
                        f"OrderModel balansida yetarli mablag' yo'q: Mavjud {remaining_balance}"
                    )

                # Oylik so'mda, qarz dollar bo'lsa, konvertatsiya qilish kerak
                uzs_amount = amount
                if original_currency == 'USD':
                    # Joriy dollar kursini olish (biznes logikaga qarab o'zgartirish mumkin)
                    exchange_rate = original_expense.exchange_rate
                    if not exchange_rate:
                        return ApiResponse.error("Dollar kursi topilmadi")

                    # So'mdagi maoshdan dollardagi qarzni ushlab qolish uchun konvertatsiya
                    uzs_amount = amount * exchange_rate

                # Maosh to'lovi (Avans) uchun xarajat yaratish

                # Oylik to'lovi yozuvini yaratish
                salary_payment = SalaryPayment.objects.create(
                    employee=employee,
                    payment_type='SALARY',
                    amount=uzs_amount,
                    period_type='MONTHLY',
                    month=timezone.now().month,
                    year=timezone.now().year,
                    order_model=order_model,
                    payment_date=timezone.now(),
                    description=f"Qarz qaytarish uchun oylikdan ushlab qolish: {amount} {original_currency}. {description}",
                    created_by=created_by
                )

                # OrderModelSalaryPayment yaratish - bu model balansini yangilash uchun kerak
                OrderModelSalaryPayment.objects.create(
                    order_model=order_model,
                    payment_type='SALARY',
                    amount=uzs_amount,
                    payment_date=timezone.now().date(),
                    expense=loan.expense,
                    employee=employee,
                    description=f"Qarz qaytarish uchun oylikdan ushlab qolish: {amount} {original_currency}. {description}",
                    created_by=created_by
                )

                # OrderModel balansini yangilash

                # Qarz to'lovini yaratish
                repayment = LoanRepayment.objects.create(
                    loan=loan,
                    amount=amount,
                    payment_type='SALARY_DEDUCTION',
                    payment_date=timezone.now(),
                    description=description,
                    income=None,  # Maoshdan ushlab qolishda income ko'rsatilmaydi
                    created_by=created_by
                )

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

            # Qarz ma'lumotlarini yangilash
            loan.paid_amount += amount
            loan.remaining_amount -= amount

            # Status yangilash
            if loan.remaining_amount <= 0:
                loan.status = 'PAID'
            elif loan.paid_amount > 0:
                loan.status = 'PARTIALLY_PAID'

            loan.save()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success(
                "Qarz to'lovi muvaffaqiyatli qo'shildi",
                201
            )

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarz to'lovini yaratishda xatolik: {str(e)}")


class EmployeeLoansListView(APIView):
    """
    Xodimlar qarzlari ro'yxatini olish
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Xodimlar qarzlari ro'yxatini olish

        Filtrlar:
        - employee_id: Xodim ID bo'yicha filtrlash
        - status: Status bo'yicha filtrlash (ACTIVE, PARTIALLY_PAID, PAID, CANCELLED)
        - from_date: Shu sanadan keyingi qarzlarni olish
        - to_date: Shu sanagacha qarzlarni olish
        - due_date_from: Qaytarish sanasi shu sanadan keyin bo'lgan qarzlarni olish
        - due_date_to: Qaytarish sanasi shu sanagacha bo'lgan qarzlarni olish
        """
        # Filtrlarni olish
        employee_id = request.query_params.get('employee_id')
        status = request.query_params.get('status')
        from_date = request.query_params.get('from_date')
        to_date = request.query_params.get('to_date')
        due_date_from = request.query_params.get('due_date_from')
        due_date_to = request.query_params.get('due_date_to')
        employers = Employees.objects.filter(branch_id=request.branch_id)
        # Asosiy so'rov
        loans = EmployeeLoan.objects.filter(employee__in=employers).order_by('-loan_date')

        # Filtrlarni qo'llash
        if employee_id:
            loans = loans.filter(employee_id=employee_id)

        if status:
            loans = loans.filter(status=status)

        if from_date:
            try:
                from_date = datetime.strptime(from_date, '%Y-%m-%d').date()
                loans = loans.filter(loan_date__date__gte=from_date)
            except ValueError:
                return ApiResponse.error("from_date formati noto'g'ri. Format: YYYY-MM-DD")

        if to_date:
            try:
                to_date = datetime.strptime(to_date, '%Y-%m-%d').date()
                loans = loans.filter(loan_date__date__lte=to_date)
            except ValueError:
                return ApiResponse.error("to_date formati noto'g'ri. Format: YYYY-MM-DD")

        if due_date_from:
            try:
                due_date_from = datetime.strptime(due_date_from, '%Y-%m-%d').date()
                loans = loans.filter(due_date__gte=due_date_from)
            except ValueError:
                return ApiResponse.error("due_date_from formati noto'g'ri. Format: YYYY-MM-DD")

        if due_date_to:
            try:
                due_date_to = datetime.strptime(due_date_to, '%Y-%m-%d').date()
                loans = loans.filter(due_date__lte=due_date_to)
            except ValueError:
                return ApiResponse.error("due_date_to formati noto'g'ri. Format: YYYY-MM-DD")

        # Sahifalash (pagination)

        total_count = loans.count()

        # Natijalar
        serialized_loans = EmployeeLoanSerializer(loans, many=True).data

        return ApiResponse.success("Qarzlar ro'yxati", {
            'loans': serialized_loans,
            'total_count': total_count,
        })


class EmployeeLoanDetailView(APIView):
    """
    Xodim qarzi tafsilotlarini olish
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, loan_id):
        """
        Qarz tafsilotlarini olish

        Path Parameter:
        - loan_id: Qarz ID
        """
        try:
            # Qarzni olish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)

            # Qarz to'lovlarini olish
            repayments = LoanRepayment.objects.filter(loan=loan).order_by('-payment_date')

            # Natijalarni serializatsiya qilish
            loan_data = EmployeeLoanSerializer(loan).data
            repayments_data = LoanRepaymentSerializer(repayments, many=True).data

            # Qo'shimcha ma'lumotlar
            employee_data = {
                'id': loan.employee.id,
                'name': loan.employee.name,
                'phone': loan.employee.phone,
                'birthday': loan.employee.birthday,
                'hiring_date': loan.employee.hiring_date,
                'address': loan.employee.address,
                'department': loan.employee.department.name if loan.employee.department else None,
                'group': loan.employee.group.name if loan.employee.group else None
            }

            # Xodim balansi
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=loan.employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )

            balance_data = {
                'total_earned': employee_balance.total_earned,
                'total_paid': employee_balance.total_paid,
                'current_balance': employee_balance.current_balance,
                'last_updated': employee_balance.last_updated
            }

            # Davomat ma'lumotlari (oxirgi 30 kun)
            from employer.models.models import Attendance
            today = timezone.now().date()
            month_ago = today - timedelta(days=30)

            attendance = Attendance.objects.filter(
                employee=loan.employee,
                date__gte=month_ago
            ).order_by('-date')

            attendance_data = {
                'present_days': attendance.filter(status='PRESENT').count(),
                'absent_days': attendance.filter(status='ABSENT').count(),
                'late_days': attendance.filter(status='LATE').count(),
                'overtime_days': attendance.filter(status='OVERTIME').count(),
                'total_days': attendance.count()
            }

            # Umumiy ma'lumotlar
            result = {
                'loan': loan_data,
                'repayments': repayments_data,
                'employee': employee_data,
                'employee_balance': balance_data,
                'attendance': attendance_data,
                'total_paid': sum(repayment.amount for repayment in repayments),
                'payment_info': {
                    'cash_payments': repayments.filter(payment_type='CASH_PAYMENT').count(),
                    'salary_deductions': repayments.filter(payment_type='SALARY_DEDUCTION').count(),
                    'total_payments': repayments.count()
                }
            }

            return ApiResponse.success("Qarz tafsilotlari", result)

        except Exception as e:
            return ApiResponse.error(f"Qarz tafsilotlarini olishda xatolik: {str(e)}")


class EmployeeLoanCancelView(APIView):
    """
    Xodim qarzini bekor qilish
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request, loan_id):
        """
        Qarzni bekor qilish

        Path Parameter:
        - loan_id: Qarz ID

        Request Body:
        {
            "reason": "Bekor qilish sababi"
        }
        """
        # Tranzaksiyani boshlash
        sid = transaction.savepoint()

        try:
            # Qarzni olish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)
            reason = request.data.get('reason', 'Qarz bekor qilindi')

            # Qarz statusini tekshirish
            if loan.status == 'CANCELLED':
                return ApiResponse.error("Qarz allaqachon bekor qilingan")

            if loan.status == 'PAID':
                return ApiResponse.error("To'langan qarz bekor qilinmaydi")

            # Qarz to'lovlari borligini tekshirish
            repayments_count = LoanRepayment.objects.filter(loan=loan).count()
            if repayments_count > 0:
                return ApiResponse.error(
                    f"Qarz bekor qilinmadi chunki allaqachon {repayments_count} ta to'lov mavjud. "
                    "To'lanmagan qismni kechirishingiz mumkin."
                )

            # Qarz statusini o'zgartirish
            loan.status = 'CANCELLED'
            loan.description += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] Bekor qilindi: {reason}"
            loan.save()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Qarz muvaffaqiyatli bekor qilindi", EmployeeLoanSerializer(loan).data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarzni bekor qilishda xatolik: {str(e)}")


class EmployeeLoanForgiveView(APIView):
    """
    Xodim qarzini kechirish (qolgan qismini)
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def post(self, request, loan_id):
        """
        Qarzni kechirish (qolgan qismini)

        Path Parameter:
        - loan_id: Qarz ID

        Request Body:
        {
            "reason": "Kechirish sababi"
        }
        """
        # Tranzaksiyani boshlash
        sid = transaction.savepoint()

        try:
            # Qarzni olish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)
            reason = request.data.get('reason', 'Qarz kechirildi')

            # Qarz statusini tekshirish
            if loan.status == 'CANCELLED':
                return ApiResponse.error("Bekor qilingan qarz kechirilmaydi")

            if loan.status == 'PAID':
                return ApiResponse.error("To'langan qarz kechirilmaydi")

            if loan.remaining_amount <= 0:
                return ApiResponse.error("Qolgan qarz summasi 0, kechirishning hojati yo'q")

            # Qarz statusini o'zgartirish
            previous_remaining = loan.remaining_amount
            loan.remaining_amount = 0
            loan.status = 'PAID'
            loan.description += f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] {previous_remaining} miqdordagi qolgan qarz kechirildi: {reason}"
            loan.save()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Qarz qoldig'i muvaffaqiyatli kechirildi", EmployeeLoanSerializer(loan).data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarzni kechirishda xatolik: {str(e)}")


class EmployeeLoanReminderView(APIView):
    """
    Muddati o'tgan qarzlarni aniqlash va eslatma yuborish
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Muddati o'tgan qarzlarni olish
        """
        try:
            # Bugungi sana
            today = timezone.now().date()

            # Muddati o'tgan va to'lanmagan qarzlar
            overdue_loans = EmployeeLoan.objects.filter(
                due_date__lt=today,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            ).order_by('due_date')

            # Natijalar
            serialized_loans = EmployeeLoanSerializer(overdue_loans, many=True).data

            # Qo'shimcha ma'lumotlar
            result = []
            for loan in overdue_loans:
                days_overdue = (today - loan.due_date).days

                loan_data = EmployeeLoanSerializer(loan).data
                loan_data['days_overdue'] = days_overdue
                loan_data['employee_name'] = loan.employee.name
                loan_data['employee_phone'] = loan.employee.phone

                result.append(loan_data)

            return ApiResponse.success("Muddati o'tgan qarzlar", {
                'overdue_loans': result,
                'total_count': overdue_loans.count(),
                'total_amount': sum(loan.remaining_amount for loan in overdue_loans)
            })

        except Exception as e:
            return ApiResponse.error(f"Muddati o'tgan qarzlarni olishda xatolik: {str(e)}")


from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Sum, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.salary import EmployeeLoanSerializer
from employer.models.mdoels2 import OrderModels
from employer.models.models import Attendance, Employees, Branch
from employer.models.salary import (
    EmployeeBalance, EmployeeLoan, Salary, SalaryPayment,
    Income, Expense, LoanRepayment
)


class EmployeeLoanUpdateView(APIView):
    """
    Qarz ma'lumotlarini yangilash
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    @transaction.atomic
    def patch(self, request, loan_id):
        """
        Qarz ma'lumotlarini yangilash

        Path Parameter:
        - loan_id: Qarz ID

        Request Body:
        {
            "amount": 1200000,             # Yangi qarz summasi (ixtiyoriy)
            "due_date": "2023-12-31",      # Yangi qaytarish sanasi (ixtiyoriy)
            "repayment_method": "CASH_PAYMENT",  # Yangi qaytarish usuli (ixtiyoriy)
            "description": "Yangilangan tavsif..."  # Yangi tavsif (ixtiyoriy)
        }
        """
        # Tranzaksiyani boshlash
        sid = transaction.savepoint()

        try:
            # Qarzni olish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)

            # Qarz to'lanmagan bo'lishi kerak
            if loan.status == 'PAID':
                return ApiResponse.error("To'langan qarzni o'zgartirib bo'lmaydi")

            if loan.status == 'CANCELLED':
                return ApiResponse.error("Bekor qilingan qarzni o'zgartirib bo'lmaydi")

            # Qarz to'lovlari bo'lmasligi kerak
            repayments_count = LoanRepayment.objects.filter(loan=loan).count()
            if repayments_count > 0:
                return ApiResponse.error(
                    f"Qarz o'zgartirilmadi chunki allaqachon {repayments_count} ta to'lov mavjud."
                )

            # Yangilanadigan maydonlar
            amount = request.data.get('amount')
            due_date = request.data.get('due_date')
            repayment_method = request.data.get('repayment_method')
            description = request.data.get('description')

            # Kamida bitta maydon bo'lishi kerak
            if not (amount or due_date or repayment_method or description):
                return ApiResponse.error(
                    "Kamida bitta maydon ko'rsatilishi kerak (amount, due_date, repayment_method, description)")

            # Summa yangilanishi
            if amount:
                try:
                    amount = float(amount)
                    if amount <= 0:
                        return ApiResponse.error(f"Noto'g'ri summa: {amount}")

                    # Qarz summasi va qolgan qismini yangilash
                    previous_amount = loan.amount
                    loan.amount = amount
                    loan.remaining_amount = amount

                    # Qarz uchun xarajat yozuvini yangilash
                    if loan.expense:
                        expense = loan.expense
                        expense.amount = amount

                        # So'mdagi ekvivalentni hisoblash
                        if expense.currency == 'USD' and expense.exchange_rate:
                            expense.uzs_equivalent = amount * expense.exchange_rate
                        else:
                            expense.uzs_equivalent = amount

                        expense.save()

                except (ValueError, TypeError):
                    return ApiResponse.error("Summa son formatida bo'lishi kerak")

            # Qaytarish sanasi yangilanishi
            if due_date:
                try:
                    due_date = datetime.strptime(due_date, '%Y-%m-%d').date()

                    # Qaytarish sanasi bugundan keyin bo'lishi kerak
                    if due_date <= timezone.now().date():
                        return ApiResponse.error("Qaytarish sanasi bugundan keyin bo'lishi kerak")

                    loan.due_date = due_date
                except ValueError:
                    return ApiResponse.error("Qaytarish sanasi formati noto'g'ri. Format: YYYY-MM-DD")

            # Qaytarish usuli yangilanishi
            if repayment_method:
                if repayment_method not in ['SALARY_DEDUCTION', 'CASH_PAYMENT']:
                    return ApiResponse.error("Qaytarish usuli SALARY_DEDUCTION yoki CASH_PAYMENT bo'lishi kerak")

                loan.repayment_method = repayment_method

            # Tavsif yangilanishi
            if description:
                previous_description = loan.description
                loan.description = description

            # O'zgarishlar tarixini saqlash
            update_history = f"\n[{timezone.now().strftime('%Y-%m-%d %H:%M')}] Qarz ma'lumotlari yangilandi."

            if amount:
                update_history += f" Summa: {previous_amount} → {amount}."

            if due_date:
                update_history += f" Qaytarish sanasi: {loan.due_date.strftime('%Y-%m-%d') if loan.due_date else 'Belgilanmagan'} → {due_date.strftime('%Y-%m-%d')}."

            if repayment_method:
                update_history += f" Qaytarish usuli: {loan.get_repayment_method_display()} → {dict(loan.REPAYMENT_METHODS).get(repayment_method)}."

            if description and previous_description != description:
                update_history += f" Tavsif yangilandi."

            loan.description += update_history

            # Qarzni saqlash
            loan.save()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Qarz ma'lumotlari muvaffaqiyatli yangilandi", EmployeeLoanSerializer(loan).data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarz ma'lumotlarini yangilashda xatolik: {str(e)}")

    @transaction.atomic
    def delete(self, request, loan_id):
        """
        Qarzni o'chirish (faqat to'lanmagan va to'lovlari bo'lmagan qarzlar)

        Path Parameter:
        - loan_id: Qarz ID
        """
        # Tranzaksiyani boshlash
        sid = transaction.savepoint()

        try:
            # Qarzni olish
            loan = get_object_or_404(EmployeeLoan, id=loan_id)

            # Qarz to'lanmagan bo'lishi kerak
            if loan.status == 'PAID':
                return ApiResponse.error("To'langan qarzni o'chirib bo'lmaydi")

            if loan.status == 'CANCELLED':
                return ApiResponse.error("Bekor qilingan qarzni o'chirib bo'lmaydi")

            # Qarz to'lovlari bo'lmasligi kerak
            repayments_count = LoanRepayment.objects.filter(loan=loan).count()
            if repayments_count > 0:
                return ApiResponse.error(
                    f"Qarz o'chirilmadi chunki allaqachon {repayments_count} ta to'lov mavjud. "
                    "Qarzni bekor qilish orqali bajarilishi mumkin."
                )

            # Qarz ma'lumotlari
            loan_data = EmployeeLoanSerializer(loan).data

            # Qarz uchun xarajat yozuvini olish
            expense = loan.expense

            # Qarzni o'chirish
            if expense:
                # Income manbasi qolgan miqdorini qaytarish
                income = expense.income_source
                if income:
                    income.remaining_amount += expense.uzs_equivalent
                    income.is_fully_spent = False
                    income.save()

                # Xarajatni o'chirish
                expense.delete()

            # Qarzni o'chirish
            loan.delete()

            # Tranzaksiyani tasdiqlash
            transaction.savepoint_commit(sid)

            return ApiResponse.success("Qarz muvaffaqiyatli o'chirildi", loan_data)

        except Exception as e:
            # Xatolik yuz berganda tranzaksiyani bekor qilish
            transaction.savepoint_rollback(sid)
            return ApiResponse.error(f"Qarzni o'chirishda xatolik: {str(e)}")


class EmployeeLoanEligibilityView(APIView):
    """
    Xodimning qarz olish huquqini tekshirish
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, employee_id):
        """
        Xodim qarz olish uchun ma'lumotlarni tekshirish

        Path Parameter:
        - employee_id: Xodim ID
        """
        try:
            # Xodimni olish
            employee = get_object_or_404(Employees, id=employee_id)

            # Bugungi sana va 3 oy oldingi sanani hisoblash
            today = timezone.now().date()
            three_months_ago = today - timedelta(days=90)

            # Mavjud faol qarzlar
            active_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            ).order_by('-loan_date')

            # Faol qarzlar ma'lumotlari
            active_loans_data = EmployeeLoanSerializer(active_loans, many=True).data

            # To'langan qarzlar
            paid_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status='PAID'
            ).order_by('-loan_date')

            # To'langan qarzlar ma'lumotlari
            paid_loans_data = EmployeeLoanSerializer(paid_loans, many=True).data

            # Bekor qilingan qarzlar
            cancelled_loans = EmployeeLoan.objects.filter(
                employee=employee,
                status='CANCELLED'
            ).order_by('-loan_date')

            # Bekor qilingan qarzlar ma'lumotlari
            cancelled_loans_data = EmployeeLoanSerializer(cancelled_loans, many=True).data

            # Mavjud qarzlar summasi
            total_active_loans_amount = sum(loan.remaining_amount for loan in active_loans)

            # Davomat bo'yicha kelgan kunlari
            attendance_present_days = Attendance.objects.filter(
                employee=employee,
                date__gte=three_months_ago,
                status='PRESENT'
            ).count()

            # Oxirgi 3 oyda qilgan ishlari va olgan maoshlari
            salaries = Salary.objects.filter(
                employee=employee,
                date__gte=three_months_ago
            )

            payments = SalaryPayment.objects.filter(
                employee=employee,
                payment_date__gte=three_months_ago,
            )

            # O'rtacha oylik daromad (3 oylik umumiy / 3)
            total_earned = sum(salary.amount for salary in salaries)
            avg_monthly_income = total_earned / 3 if total_earned > 0 else 0

            # O'rtacha oylik to'lov (3 oylik umumiy / 3)
            total_paid = sum(payment.amount for payment in payments)
            avg_monthly_payment = total_paid / 3 if total_paid > 0 else 0

            # Xodimning ishonchliligi va to'lov qobiliyatini baholash
            reliability_score = 0

            # 1. Davomat yaxshi bo'lsa (+2 ball)
            if attendance_present_days >= 60:  # 3 oyda 60+ kun kelgan
                reliability_score += 2
                attendance_note = "A'lo darajada (60+ kun)"
            elif attendance_present_days >= 45:  # 3 oyda 45+ kun kelgan
                reliability_score += 1
                attendance_note = "Yaxshi daraja (45+ kun)"
            else:
                attendance_note = "Past daraja (<45 kun)"

            # 2. O'rtacha oylik daromad mavjud qarzlardan kamida 3 barobar ko'p bo'lsa (+2 ball)
            if total_active_loans_amount == 0:
                income_note = "Qarzlar mavjud emas"
                reliability_score += 2
            elif avg_monthly_income > 0 and (avg_monthly_income >= total_active_loans_amount * 3):
                reliability_score += 2
                income_note = "Daromad qarzlardan 3+ barobar ko'p"
            elif avg_monthly_income > 0 and (avg_monthly_income >= total_active_loans_amount * 2):
                reliability_score += 1
                income_note = "Daromad qarzlardan 2+ barobar ko'p"
            else:
                income_note = "Daromad qarzlarga nisbatan kam"

            # 3. Oldingi qarzlarni o'z vaqtida to'lagan bo'lsa (+2 ball)
            if paid_loans.count() >= 3:
                reliability_score += 2
                payment_history_note = "A'lo daraja (3+ to'langan qarz)"
            elif paid_loans.count() >= 1:
                reliability_score += 1
                payment_history_note = "Yaxshi daraja (1+ to'langan qarz)"
            else:
                payment_history_note = "Qarz to'lash tarixi mavjud emas"

            # Xodim balansi
            employee_balance, created = EmployeeBalance.objects.get_or_create(
                employee=employee,
                defaults={'total_earned': 0, 'total_paid': 0, 'current_balance': 0}
            )

            # Maximal qarz miqdori hisoblash (o'rtacha oylik daromadning 50%)
            max_loan_amount = avg_monthly_income * 0.5

            # Muddati o'tgan qarzlar
            overdue_loans = active_loans.filter(due_date__lt=today)
            has_overdue_loans = overdue_loans.exists()

            # Qarz olish huquqi mavjudligini aniqlash
            is_eligible = reliability_score >= 3 and not has_overdue_loans

            # Qarz olishga to'sqinlik qiluvchi sabablarni ro'yxati
            rejection_reasons = []

            if reliability_score < 3:
                rejection_reasons.append(f"Ishonchlilik ko'rsatkichi past: {reliability_score}/6 ball")

            if has_overdue_loans:
                rejection_reasons.append("Muddati o'tgan qarzlar mavjud")

            if avg_monthly_income < total_active_loans_amount:
                rejection_reasons.append("Oylik daromad mavjud qarzlardan kam")

            # Natija
            result = {
                'employee': {
                    'id': employee.id,
                    'name': employee.name,
                    'phone': employee.phone,
                    'birthday': employee.birthday,
                    'hiring_date': employee.hiring_date,
                    'address': employee.address,
                    'branch': employee.branch.name if employee.branch else None,
                    'department': employee.department.name if employee.department else None,
                    'group': employee.group.name if employee.group else None
                },
                'loans': {
                    'active_loans': active_loans_data,
                    'active_loans_count': active_loans.count(),
                    'active_loans_total': total_active_loans_amount,
                    'paid_loans': paid_loans_data,
                    'paid_loans_count': paid_loans.count(),
                    'cancelled_loans': cancelled_loans_data,
                    'cancelled_loans_count': cancelled_loans.count(),
                    'overdue_loans_count': overdue_loans.count(),
                    'has_overdue_loans': has_overdue_loans
                },
                'financial': {
                    'total_earned': employee_balance.total_earned,
                    'total_paid': employee_balance.total_paid,
                    'current_balance': employee_balance.current_balance,
                    'avg_monthly_income': avg_monthly_income,
                    'avg_monthly_payment': avg_monthly_payment,
                    'attendance_days': attendance_present_days
                },
                'eligibility': {
                    'is_eligible': is_eligible,
                    'reliability_score': reliability_score,
                    'max_loan_amount': max_loan_amount,
                    'rejection_reasons': rejection_reasons,
                    'attendance_note': attendance_note,
                    'income_note': income_note,
                    'payment_history_note': payment_history_note
                }
            }

            return ApiResponse.success(
                "Xodim qarz olish huquqi ma'lumotlari",
                result
            )

        except Exception as e:
            return ApiResponse.error(f"Ma'lumotlarni olishda xatolik: {str(e)}")


class EmployeeLoansOverviewView(APIView):
    """
    Xodimlar qarzlari umumiy statistikasi
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Qarzlar bo'yicha umumiy statistika
        """
        try:
            # Bugungi sana
            today = timezone.now().date()

            # Filial bo'yicha filtrlash
            branch_id = request.branch_id
            branch_filter = Q(employee__branch_id=branch_id) if branch_id else Q()

            # Barcha qarzlar
            all_loans = EmployeeLoan.objects.filter(branch_filter)

            # Status bo'yicha guruhlash
            active_loans = all_loans.filter(status='ACTIVE')
            partially_paid_loans = all_loans.filter(status='PARTIALLY_PAID')
            paid_loans = all_loans.filter(status='PAID')
            cancelled_loans = all_loans.filter(status='CANCELLED')

            # Muddati o'tgan qarzlar
            overdue_loans = all_loans.filter(
                status__in=['ACTIVE', 'PARTIALLY_PAID'],
                due_date__lt=today
            )

            # Bugun berilgan qarzlar
            today_loans = all_loans.filter(
                loan_date__date=today
            )

            # Shu oyda berilgan qarzlar
            current_month = today.month
            current_year = today.year
            month_loans = all_loans.filter(
                loan_date__month=current_month,
                loan_date__year=current_year
            )

            # To'lov usuli bo'yicha guruhlash
            salary_deduction_loans = all_loans.filter(repayment_method='SALARY_DEDUCTION')
            cash_payment_loans = all_loans.filter(repayment_method='CASH_PAYMENT')

            # Qarzlar summasi
            active_loans_sum = sum(loan.remaining_amount for loan in active_loans)
            partially_paid_loans_sum = sum(loan.remaining_amount for loan in partially_paid_loans)
            paid_loans_sum = sum(loan.amount for loan in paid_loans)
            cancelled_loans_sum = sum(loan.amount for loan in cancelled_loans)
            overdue_loans_sum = sum(loan.remaining_amount for loan in overdue_loans)

            # Natija
            result = {
                'total_stats': {
                    'all_loans_count': all_loans.count(),
                    'active_loans_count': active_loans.count(),
                    'partially_paid_loans_count': partially_paid_loans.count(),
                    'paid_loans_count': paid_loans.count(),
                    'cancelled_loans_count': cancelled_loans.count(),
                    'overdue_loans_count': overdue_loans.count(),
                },
                'financial_stats': {
                    'active_loans_sum': active_loans_sum,
                    'partially_paid_loans_sum': partially_paid_loans_sum,
                    'total_outstanding': active_loans_sum + partially_paid_loans_sum,
                    'paid_loans_sum': paid_loans_sum,
                    'cancelled_loans_sum': cancelled_loans_sum,
                    'overdue_loans_sum': overdue_loans_sum,
                },
                'period_stats': {
                    'today_loans_count': today_loans.count(),
                    'today_loans_sum': sum(loan.amount for loan in today_loans),
                    'month_loans_count': month_loans.count(),
                    'month_loans_sum': sum(loan.amount for loan in month_loans),
                },
                'method_stats': {
                    'salary_deduction_loans_count': salary_deduction_loans.count(),
                    'cash_payment_loans_count': cash_payment_loans.count(),
                    'salary_deduction_loans_sum': sum(loan.amount for loan in salary_deduction_loans),
                    'cash_payment_loans_sum': sum(loan.amount for loan in cash_payment_loans),
                }
            }

            return ApiResponse.success("Qarzlar bo'yicha umumiy statistika", result)

        except Exception as e:
            return ApiResponse.error(f"Statistikani olishda xatolik: {str(e)}")