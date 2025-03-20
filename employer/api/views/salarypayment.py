from datetime import datetime
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum, Q, Value, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.models import Employees
from employer.models.salary import EmployeeLoan
from employer.models.salary import (
    Salary, EmployeeAdvance, EmployeeTransportAllowance, Income,
    SalaryPayment
)
from user.models import User


class EmployeeSalaryReportView(APIView):
    """
    CEO uchun xodimlar maosh va avans hisoboti
    Bu view quyidagi imkoniyatlarni taqdim etadi:
    - Oylik toʻlanmagan xodimlar roʻyxatini chiqarish
    - Har bir xodimning toʻlanmagan maoshi va berilgan avanslari hisoboti
    - Kompaniya tomonidan toʻlanishi kerak boʻlgan umumiy qarz (maosh)
    - Filtrlash imkoniyatlari (sana, davr, xodim turi va hokazo)
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Xodimlar maosh va avans hisobotini olish

        Query Parametrlari:
            - start_date: Boshlanish sanasi (format: YYYY-MM-DD)
            - end_date: Tugash sanasi (format: YYYY-MM-DD)
            - period_type: Davr turi (options: current_month, previous_month, custom)
            - month: Oy raqami (1-12)
            - year: Yil (masalan: 2025)
            - employee_type: Xodim turi (options: hourly, piece_work, all)
            - employee_id: Xodim ID raqami
            - include_paid: Toʻlangan maoshlarni ham qoʻshish (true/false)
            - group_by: Guruhlash turi (options: employee, department, none)
        """
        try:
            branch_id = request.branch_id
            today = timezone.now().date()

            # Filtr parametrlarini olish
            start_date = None
            end_date = None
            period_type = request.query_params.get('period_type', 'current_month')
            employee_type = request.query_params.get('employee_type', 'all')
            employee_id = request.query_params.get('employee_id')
            include_paid = request.query_params.get('include_paid', 'false').lower() == 'true'
            group_by = request.query_params.get('group_by', 'none')

            # Davr turini tekshirish va sanalarni aniqlash
            if period_type == 'current_month':
                # Joriy oy
                start_date = today.replace(day=1)
                next_month = today.replace(day=28) + timedelta(days=4)
                end_date = next_month.replace(day=1) - timedelta(days=1)
            elif period_type == 'previous_month':
                # Oʻtgan oy
                first_day = today.replace(day=1)
                start_date = (first_day - timedelta(days=1)).replace(day=1)
                end_date = first_day - timedelta(days=1)
            elif period_type == 'custom':
                # Maxsus davr
                start_date_str = request.query_params.get('start_date')
                end_date_str = request.query_params.get('end_date')

                if not start_date_str or not end_date_str:
                    return ApiResponse.error(
                        "Custom davr uchun start_date va end_date parametrlari talab qilinadi",
                        status=status.HTTP_400_BAD_REQUEST
                    )

                try:
                    start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
                    end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
                except ValueError:
                    return ApiResponse.error(
                        "Notoʻgʻri sana formati. Format: YYYY-MM-DD",
                        status=status.HTTP_400_BAD_REQUEST
                    )
            else:
                # Oy va yil boʻyicha
                month_str = request.query_params.get('month')
                year_str = request.query_params.get('year')

                if not month_str or not year_str:
                    return ApiResponse.error(
                        "month va year parametrlari talab qilinadi",
                        status=status.HTTP_400_BAD_REQUEST
                    )

                try:
                    month = int(month_str)
                    year = int(year_str)

                    if month < 1 or month > 12:
                        return ApiResponse.error(
                            "Notoʻgʻri oy raqami. 1 dan 12 gacha boʻlishi kerak",
                            status=status.HTTP_400_BAD_REQUEST
                        )

                    start_date = datetime(year, month, 1).date()

                    # Oyning oxirgi kunini aniqlash
                    if month == 12:
                        end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
                    else:
                        end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
                except ValueError:
                    return ApiResponse.error(
                        "Notoʻgʻri oy yoki yil formati",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Xodimlar filtrini tayyorlash
            employee_filters = {'branch_id': branch_id, 'status': 'working'}

            if employee_id:
                employee_filters['id'] = employee_id

            if employee_type != 'all':
                employee_filters['payment_type'] = employee_type

            # Xodimlarni olish
            employees = Employees.objects.filter(**employee_filters)

            # Har bir xodim uchun maosh va avans ma'lumotlarini tayyorlash
            employee_reports = []
            total_unpaid_salary = Decimal('0')
            total_advance_amount = Decimal('0')
            total_debt = Decimal('0')

            for employee in employees:
                # Xodimning ma'lum davrdagi maoshlari
                salary_filters = {
                    'employee': employee,
                    'date__gte': start_date,
                    'date__lte': end_date
                }

                if not include_paid:
                    salary_filters['paid'] = False

                salaries = Salary.objects.filter(**salary_filters)

                # Xodimning ma'lum davrdagi avanslari
                advance_filters = {
                    'employee': employee
                }

                # Avanslar sanasi filtrini qo'shish
                advance_date_filter = Q(advance_date__gte=start_date) & Q(advance_date__lte=end_date)

                # Agar ma'lum oy uchun avans berilgan bo'lsa
                month_filter = Q(advance_type='MONTH')
                if period_type in ['current_month', 'previous_month'] or (
                        period_type != 'custom' and month_str and year_str):
                    if period_type == 'current_month':
                        month = today.month
                        year = today.year
                    elif period_type == 'previous_month':
                        prev_month = today.replace(day=1) - timedelta(days=1)
                        month = prev_month.month
                        year = prev_month.year
                    else:
                        month = int(month_str)
                        year = int(year_str)

                    month_filter = month_filter & Q(month=month) & Q(year=year)

                # Davr uchun avans
                period_filter = Q(
                    advance_type='PERIOD',
                    period_start__lte=end_date,
                    period_end__gte=start_date
                )

                # Umumiy avans (har qanday davr uchun)
                general_filter = Q(advance_type='GENERAL') & advance_date_filter

                # Filtrlarni birlashtirish
                advance_filters_combined = month_filter | period_filter | general_filter

                advances = EmployeeAdvance.objects.filter(
                    Q(**advance_filters) & advance_filters_combined
                )

                # Maosh summalari
                total_salary = salaries.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Avans summalari
                total_advance = advances.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # To'lanishi kerak bo'lgan sof maosh (avans ayrilgan)
                net_salary = total_salary - total_advance

                # Transport to'lovlari
                transport_allowances = EmployeeTransportAllowance.objects.filter(
                    employee=employee,
                    date__gte=start_date,
                    date__lte=end_date,
                    is_paid=False
                )
                transport_amount = transport_allowances.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Xodimning qarzlari
                loans = EmployeeLoan.objects.filter(
                    employee=employee,
                    status__in=['ACTIVE', 'PARTIALLY_PAID']
                )
                loan_amount = loans.aggregate(
                    total=Coalesce(Sum('remaining_amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Xodim ma'lumotlari
                employee_data = {
                    'id': employee.id,
                    'name': employee.name,
                    'type': getattr(employee, 'type', ''),
                    'payment_type': getattr(employee, 'payment_type', ''),
                    'department': getattr(employee.department, 'name', '') if hasattr(employee, 'department') else '',
                    'group': getattr(employee.group, 'name', '') if hasattr(employee, 'group') else '',
                    'total_salary': float(total_salary),
                    'total_advance': float(total_advance),
                    'net_salary': float(net_salary),
                    'transport_amount': float(transport_amount),
                    'loan_amount': float(loan_amount),
                    'total_debt': float(net_salary + transport_amount),  # Jami qarz
                    'salaries': [],
                    'advances': []
                }

                # Kunlik maoshlar
                for salary in salaries:
                    employee_data['salaries'].append({
                        'id': salary.id,
                        'date': salary.date.strftime('%Y-%m-%d'),
                        'amount': float(salary.amount),
                        'paid': salary.paid
                    })

                # Avanslar
                for advance in advances:
                    period_info = ""
                    if advance.advance_type == 'MONTH' and advance.month and advance.year:
                        period_info = f"{advance.month}-oy, {advance.year}"
                    elif advance.advance_type == 'PERIOD' and advance.period_start and advance.period_end:
                        period_info = f"{advance.period_start.strftime('%Y-%m-%d')} - {advance.period_end.strftime('%Y-%m-%d')}"
                    else:
                        period_info = "Umumiy"

                    employee_data['advances'].append({
                        'id': advance.id,
                        'advance_date': advance.advance_date.strftime('%Y-%m-%d'),
                        'amount': float(advance.amount),
                        'advance_type': advance.advance_type,
                        'period_info': period_info,
                        'description': advance.description
                    })

                employee_reports.append(employee_data)

                # Umumiy summalarga qo'shish
                total_unpaid_salary += total_salary
                total_advance_amount += total_advance
                total_debt += net_salary + transport_amount

            # Guruhlash (agar so'ralgan bo'lsa)
            if group_by == 'department':
                departments = {}
                for report in employee_reports:
                    dept = report['department'] or 'Nomalum'
                    if dept not in departments:
                        departments[dept] = {
                            'department': dept,
                            'total_salary': 0,
                            'total_advance': 0,
                            'net_salary': 0,
                            'transport_amount': 0,
                            'total_debt': 0,
                            'employees': []
                        }

                    # Departament summasiga qo'shish
                    departments[dept]['total_salary'] += report['total_salary']
                    departments[dept]['total_advance'] += report['total_advance']
                    departments[dept]['net_salary'] += report['net_salary']
                    departments[dept]['transport_amount'] += report['transport_amount']
                    departments[dept]['total_debt'] += report['total_debt']
                    departments[dept]['employees'].append(report)

                # Departamentlar bo'yicha guruhlangan ma'lumotlarni qaytarish
                result = list(departments.values())
            elif group_by == 'payment_type':
                types = {}
                for report in employee_reports:
                    emp_type = report['payment_type'] or 'Nomalum'
                    if emp_type not in types:
                        types[emp_type] = {
                            'payment_type': emp_type,
                            'total_salary': 0,
                            'total_advance': 0,
                            'net_salary': 0,
                            'transport_amount': 0,
                            'total_debt': 0,
                            'employees': []
                        }

                    # Xodim turi summasiga qo'shish
                    types[emp_type]['total_salary'] += report['total_salary']
                    types[emp_type]['total_advance'] += report['total_advance']
                    types[emp_type]['net_salary'] += report['net_salary']
                    types[emp_type]['transport_amount'] += report['transport_amount']
                    types[emp_type]['total_debt'] += report['total_debt']
                    types[emp_type]['employees'].append(report)

                # Xodim turlari bo'yicha guruhlangan ma'lumotlarni qaytarish
                result = list(types.values())
            else:
                # Guruhlash yo'q, to'g'ridan-to'g'ri xodimlar ro'yxatini qaytarish
                result = employee_reports

            # Avans berish va maosh to'lash uchun kerakli bo'lgan kirim manbalari
            available_incomes = Income.objects.filter(
                branch_id=branch_id,
                is_fully_spent=False
            ).order_by('-income_date')

            # Mavjud mablag'lar summasi
            available_funds = available_incomes.aggregate(
                total=Coalesce(Sum('remaining_amount'), Value(0, output_field=DecimalField()))
            )['total']

            # Kirish manbalari haqida ma'lumot
            income_sources = []
            for income in available_incomes:
                income_sources.append({
                    'id': income.id,
                    'reference_number': income.reference_number,
                    'income_type': income.income_type,
                    'amount': float(income.amount),
                    'remaining_amount': float(income.remaining_amount),
                    'currency': income.currency,
                    'income_date': income.income_date.strftime('%Y-%m-%d')
                })

            # Natijani qaytarish
            return ApiResponse.success({
                'reports': result,
                'summary': {
                    'period': {
                        'start_date': start_date.strftime('%Y-%m-%d'),
                        'end_date': end_date.strftime('%Y-%m-%d'),
                        'period_type': period_type
                    },
                    'total_employees': len(employees),
                    'total_unpaid_salary': float(total_unpaid_salary),
                    'total_advance_amount': float(total_advance_amount),
                    'total_debt': float(total_debt),
                    'available_funds': float(available_funds),
                    'funds_status': (
                        'Yetarli' if available_funds >= total_debt else
                        'Yetarli emas' if available_funds > 0 else
                        'Mablag\' mavjud emas'
                    ),
                    'remaining_after_payments': float(available_funds - total_debt)
                },
                'income_sources': income_sources
            })

        except Exception as e:
            return ApiResponse.error(str(e))


class EmployeePaymentSimpleView(APIView):
    """
    CEO uchun xodimlar moliyaviy ma'lumotlarini oddiy ko'rinishda ko'rish.

    Har bir xodim uchun:
    - Kunlik maoshlar summasi
    - To'langan maosh summasi
    - To'lanmagan maosh
    - Berilgan avans summasi
    - Transport harajatlari
    - To'lash kerak bo'lgan summa
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        Xodimlar moliyaviy ma'lumotlarini ko'rish

        Query Parametrlari:
            - department_id: Bo'lim bo'yicha filtrlash
            - employee_status: Xodim holati (working, kicked, reserv, all)
            - payment_type: To'lov turi (hourly, piece_work, all)
            - month: Oy raqami (1-12)
            - year: Yil
        """
        try:
            branch_id = request.branch_id

            # Asosiy parametrlarni olish
            department_id = request.query_params.get('department_id')
            employee_status = request.query_params.get('employee_status', 'all')
            payment_type = request.query_params.get('payment_type', 'all')
            month = int(request.query_params.get('month', timezone.now().month))
            year = int(request.query_params.get('year', timezone.now().year))

            # Sana oralig'ini aniqlash
            start_date = datetime(year, month, 1).date()
            if month == 12:
                end_date = datetime(year + 1, 1, 1).date()
            else:
                end_date = datetime(year, month + 1, 1).date()

            # Xodimlarni filtrlash
            employee_filters = {'branch_id': branch_id}

            if department_id:
                employee_filters['department_id'] = department_id

            if employee_status != 'all':
                employee_filters['status'] = employee_status

            if payment_type != 'all':
                employee_filters['payment_type'] = payment_type

            employees = Employees.objects.filter(**employee_filters)

            # Natija uchun konteyner
            employee_list = []

            # Jami summalar
            total_salary = Decimal('0')
            total_paid = Decimal('0')
            total_advance = Decimal('0')
            total_transport = Decimal('0')
            total_to_pay = Decimal('0')
            users_list = User.objects.all().values_list('id', flat=True)
            for employee in employees:
                # Kunlik maoshlar jami summasi (so'mda)
                daily_salaries = Salary.objects.filter(
                    employee=employee,
                    date__gte=start_date,
                    date__lt=end_date
                )

                total_daily_salary = daily_salaries.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # To'langan maoshlar (so'mda)
                paid_salaries = SalaryPayment.objects.filter(
                    employee=employee,
                    payment_type='SALARY',
                    payment_date__gte=start_date,
                    payment_date__lt=end_date
                )

                total_paid_salary = paid_salaries.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Avanslar (so'mda)
                advances = EmployeeAdvance.objects.filter(
                    employee=employee,
                    advance_date__gte=start_date,
                    advance_date__lt=end_date
                )

                advance_total = advances.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Transport to'lovlari (so'mda)
                transport_allowances = EmployeeTransportAllowance.objects.filter(
                    employee=employee,
                    date__gte=start_date,
                    date__lt=end_date,
                    is_paid=False
                )

                transport_total = transport_allowances.aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # To'lanishi kerak summa hisobi (so'mda)
                unpaid_salary = total_daily_salary - total_paid_salary
                net_salary = unpaid_salary - advance_total
                payment_due = net_salary + transport_total

                # Xodim ma'lumotlari
                employee_data = {
                    'id': employee.id,
                    'name': employee.name,
                    'username': employee.user.username if employee.user_id in users_list else '',

                    'status': employee.status,
                    'payment_type': employee.payment_type,
                    'department': getattr(employee.department, 'name', '') if hasattr(employee, 'department') else '',
                    'daily_salary_total': float(total_daily_salary),
                    'paid_salary': float(total_paid_salary),
                    'unpaid_salary': float(unpaid_salary),
                    'advance': float(advance_total),
                    'transport': float(transport_total),
                    'payment_due': float(payment_due)
                }

                employee_list.append(employee_data)

                # Jami summalarga qo'shish
                total_salary += total_daily_salary
                total_paid += total_paid_salary
                total_advance += advance_total
                total_transport += transport_total
                total_to_pay += payment_due

            # Mavjud mablag'lar (so'mda)
            available_funds = Income.objects.filter(
                branch_id=branch_id,
                remaining_amount__gt=0
            ).aggregate(
                total=Coalesce(Sum('remaining_amount'), Value(0, output_field=DecimalField()))
            )['total']

            return ApiResponse.success({
                'period': {
                    'month': month,
                    'year': year,
                    'date_range': f"{start_date.strftime('%d.%m.%Y')} - {(end_date - timezone.timedelta(days=1)).strftime('%d.%m.%Y')}"
                },
                'employees': employee_list,
                'summary': {
                    'total_employees': len(employee_list),
                    'total_daily_salary': float(total_salary),
                    'total_paid_salary': float(total_paid),
                    'total_unpaid_salary': float(total_salary - total_paid),
                    'total_advance': float(total_advance),
                    'total_transport': float(total_transport),
                    'total_to_pay': float(total_to_pay),
                    'available_funds': float(available_funds),
                    'funds_status': (
                        'Yetarli' if available_funds >= total_to_pay else
                        'Yetarli emas' if available_funds > 0 else
                        'Mablag\' mavjud emas'
                    )
                }
            })

        except Exception as e:
            return ApiResponse.error(str(e))


class EmployeeFinancialDashboardView(APIView):
    """
    CEO uchun umumiy moliyaviy statistika dashboardi

    Bu view quyidagi ma'lumotlarni taqdim etadi:
    - Tanlangan davr ichida to'langan maoshlar summasi
    - To'lanmagan maoshlar (qarzdorlik)
    - Berilgan avanslar
    - Transport to'lovlari
    - Xodimlar qarzlari
    - Oyma-oy statistika
    """
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request):
        """
        CEO dashboardi uchun moliyaviy ma'lumotlarni olish

        Query Parametrlari:
            - year: Yil (default: joriy yil)
            - start_month: Boshlanish oyi (1-12)
            - end_month: Tugash oyi (1-12)
            - department_id: Bo'lim bo'yicha filtrlash
            - employee_status: Xodim holati (working, kicked, reserv, all)
            - payment_type: To'lov turi (hourly, piece_work, all)
        """
        try:
            branch_id = request.branch_id

            # Parametrlarni olish
            year = int(request.query_params.get('year', timezone.now().year))
            start_month = int(request.query_params.get('start_month', 1))
            end_month = int(request.query_params.get('end_month', 12))
            department_id = request.query_params.get('department_id')
            employee_status = request.query_params.get('employee_status', 'all')
            payment_type = request.query_params.get('payment_type', 'all')

            # Sana oralig'ini aniqlash
            start_date = datetime(year, start_month, 1).date()
            if end_month == 12:
                end_date = datetime(year + 1, 1, 1).date()
            else:
                end_date = datetime(year, end_month + 1, 1).date()

            # Xodimlarni filtrlash
            employee_filters = {'branch_id': branch_id}

            if department_id:
                employee_filters['department_id'] = department_id

            if employee_status != 'all':
                employee_filters['status'] = employee_status

            if payment_type != 'all':
                employee_filters['payment_type'] = payment_type

            employee_ids = Employees.objects.filter(**employee_filters).values_list('id', flat=True)

            # 1. To'langan maoshlar
            paid_salaries = SalaryPayment.objects.filter(
                employee_id__in=employee_ids,
                payment_date__gte=start_date,
                payment_date__lt=end_date
            )

            total_paid_salary = paid_salaries.aggregate(
                total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 2. To'lanmagan maoshlar (qarzdorlik)
            unpaid_salaries = Salary.objects.filter(
                employee_id__in=employee_ids,
                date__lt=end_date,
                paid=False
            )

            total_unpaid_salary = unpaid_salaries.aggregate(
                total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 3. Berilgan avanslar
            advances = EmployeeAdvance.objects.filter(
                employee_id__in=employee_ids,
                advance_date__gte=start_date,
                advance_date__lt=end_date
            )

            total_advance = advances.aggregate(
                total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 4. Transport to'lovlari
            transports = EmployeeTransportAllowance.objects.filter(
                employee_id__in=employee_ids,
                date__gte=start_date,
                date__lt=end_date
            )

            total_transport = transports.aggregate(
                total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 5. Xodimlar qarzlari
            loans = EmployeeLoan.objects.filter(
                employee_id__in=employee_ids,
                loan_date__gte=start_date,
                loan_date__lt=end_date
            )

            total_loan = loans.aggregate(
                total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 6. Qarz qoldiqlari
            active_loans = EmployeeLoan.objects.filter(
                employee_id__in=employee_ids,
                status__in=['ACTIVE', 'PARTIALLY_PAID']
            )

            remaining_loan = active_loans.aggregate(
                total=Coalesce(Sum('remaining_amount'), Value(0, output_field=DecimalField()))
            )['total']

            # 7. Oyma-oy statistika
            monthly_stats = []

            for month in range(start_month, end_month + 1):
                month_start = datetime(year, month, 1).date()
                if month == 12:
                    month_end = datetime(year + 1, 1, 1).date()
                else:
                    month_end = datetime(year, month + 1, 1).date()

                # Oylik to'langan maoshlar
                month_paid = SalaryPayment.objects.filter(
                    employee_id__in=employee_ids,
                    payment_date__gte=month_start,
                    payment_date__lt=month_end
                ).aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Oylik avanslar
                month_advance = EmployeeAdvance.objects.filter(
                    employee_id__in=employee_ids,
                    advance_date__gte=month_start,
                    advance_date__lt=month_end
                ).aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Oylik transport to'lovlari
                month_transport = EmployeeTransportAllowance.objects.filter(
                    employee_id__in=employee_ids,
                    date__gte=month_start,
                    date__lt=month_end
                ).aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                # Oylik qarzlar
                month_loan = EmployeeLoan.objects.filter(
                    employee_id__in=employee_ids,
                    loan_date__gte=month_start,
                    loan_date__lt=month_end
                ).aggregate(
                    total=Coalesce(Sum('amount'), Value(0, output_field=DecimalField()))
                )['total']

                monthly_stats.append({
                    'month': month,
                    'month_name': month_start.strftime('%B'),
                    'paid_salary': float(month_paid),
                    'advance': float(month_advance),
                    'transport': float(month_transport),
                    'loan': float(month_loan),
                    'total_expense': float(month_paid + month_advance + month_transport)
                })

            # 8. Xodimlar soni statistikasi
            total_employees = len(employee_ids)
            active_employees = Employees.objects.filter(
                id__in=employee_ids,
                status='working'
            ).count()

            # Natijani qaytarish
            return ApiResponse.success({
                'period': {
                    'year': year,
                    'start_month': start_month,
                    'end_month': end_month,
                    'start_date': start_date.strftime('%Y-%m-%d'),
                    'end_date': (end_date - timezone.timedelta(days=1)).strftime('%Y-%m-%d')
                },
                'employees': {
                    'total': total_employees,
                    'active': active_employees,
                    'inactive': total_employees - active_employees
                },
                'financial_summary': {
                    'total_paid_salary': float(total_paid_salary),
                    'total_unpaid_salary': float(total_unpaid_salary),
                    'total_advance': float(total_advance),
                    'total_transport': float(total_transport),
                    'total_loan': float(total_loan),
                    'remaining_loan': float(remaining_loan),
                    'total_expenses': float(total_paid_salary + total_advance + total_transport)
                },
                'monthly_stats': monthly_stats
            })

        except Exception as e:
            return ApiResponse.error(str(e))
