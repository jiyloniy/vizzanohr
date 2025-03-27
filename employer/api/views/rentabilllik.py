import calendar
import datetime
from decimal import Decimal

import numpy as np
import requests
from dateutil.relativedelta import relativedelta
from django.db.models import Sum, Avg, F, ExpressionWrapper, DecimalField, Count
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from ceo.models import ElectricityConsumption, WaterConsumption, GasConsumption, ProfitTax
from employer.models.Transport import TransportMonthly, TransportAttendance
from employer.models.mdoels2 import SewigOutputs, DailyWork
from employer.models.models import Employees, Branch, Attendance
from employer.models.salary import Salary, Expense, EmployeeTransportAllowance
from oshxona.api.xujalik.models import UtilityType, DailyUtilityConsumption
from oshxona.models import CookedMeal


class ProfitabilityAnalysisView(APIView):
    """
    View for comprehensive profitability analysis of textile factory
    Provides daily, weekly, monthly and yearly profitability reports
    """
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get_usd_rate(self):
        """Get current USD to UZS exchange rate from Central Bank API"""
        try:
            # Try to get the latest exchange rate
            response = requests.get('https://cbu.uz/uz/arkhiv-kursov-valyut/json/all/latest/')
            data = response.json()

            # Find USD rate
            for currency in data:
                if currency.get('Ccy') == 'USD':
                    return Decimal(currency.get('Rate'))

            # If USD not found, return a default rate
            return Decimal('12000.00')  # Fallback rate if API fails
        except Exception as e:
            # Log the error and return a default value
            print(f"Error fetching USD rate: {str(e)}")
            return Decimal('12000.00')  # Default rate if API fails

    def get_date_ranges(self, period_type, date_str=None):
        """
        Calculate date ranges for different period types
        period_type: 'daily', 'weekly', 'monthly' or 'yearly'
        date_str: Optional date string in format YYYY-MM-DD to use as reference
        """
        today = timezone.now().date()

        # If date provided, use it as reference
        if date_str:
            try:
                reference_date = datetime.datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                reference_date = today
        else:
            reference_date = today

        if period_type == 'daily':
            start_date = reference_date
            end_date = reference_date
        elif period_type == 'weekly':
            # Start from Monday of the current week
            start_date = reference_date - datetime.timedelta(days=reference_date.weekday())
            end_date = start_date + datetime.timedelta(days=6)
        elif period_type == 'monthly':
            # Start from first day of the current month
            start_date = reference_date.replace(day=1)
            # Last day of the current month
            last_day = calendar.monthrange(reference_date.year, reference_date.month)[1]
            end_date = reference_date.replace(day=last_day)
        elif period_type == 'yearly':
            # Start from first day of the current year
            start_date = reference_date.replace(month=1, day=1)
            # Last day of the current year
            end_date = reference_date.replace(month=12, day=31)
        else:
            # Default to daily if invalid period type
            start_date = reference_date
            end_date = reference_date

        return start_date, end_date

    def calculate_employee_costs(self, branch_id, start_date, end_date):
        """Calculate total employee salary and bonus costs from Salary model"""
        # Get all employees for this branch
        employees = Employees.objects.filter(branch_id=branch_id)

        # Get employee IDs
        employee_ids = employees.values_list('id', flat=True)

        # Get AUP vs regular employee counts
        aup_employees = employees.filter(type='AUP').count()
        regular_employees = employees.filter(type='SIMPLE').count()

        # Regular salaries from Salary model for all employees
        salary_costs = Salary.objects.filter(
            employee_id__in=employee_ids,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Average salary per employee type
        aup_salary = Salary.objects.filter(
            employee__type='AUP',
            employee_id__in=employee_ids,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(
            total=Sum('amount'),
            count=Count('employee', distinct=True)
        )

        regular_salary = Salary.objects.filter(
            employee__type='SIMPLE',
            employee_id__in=employee_ids,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(
            total=Sum('amount'),
            count=Count('employee', distinct=True)
        )

        # Calculate average salaries
        aup_avg_salary = (aup_salary['total'] / aup_salary['count']) if aup_salary['count'] else Decimal('0')
        regular_avg_salary = (regular_salary['total'] / regular_salary['count']) if regular_salary[
            'count'] else Decimal('0')

        # Bonuses and benefits
        bonus_costs = Expense.objects.filter(
            branch_id=branch_id,
            expense_date__gte=start_date,
            expense_date__lte=end_date,
            expense_type__in=['BONUS', 'BENEFITS']
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        return {
            'total_salary': salary_costs,
            'total_bonus': bonus_costs,
            'aup_employees': aup_employees,
            'aup_avg_salary': aup_avg_salary,
            'regular_employees': regular_employees,
            'regular_avg_salary': regular_avg_salary,
            'total_employee_costs': salary_costs + bonus_costs
        }

    def calculate_attendance(self, branch_id, start_date, end_date):
        """Calculate employee attendance statistics"""
        # Get attendance records for the period
        attendance_records = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        )

        # Total attendance counts
        total_days = attendance_records.count()
        present_days = attendance_records.filter(status='PRESENT').count()
        absent_days = attendance_records.filter(status='ABSENT').count()
        late_days = attendance_records.filter(status='LATE').count()
        overtime_days = attendance_records.filter(status='OVERTIME').count()

        # Calculate total work hours
        total_work_hours = attendance_records.aggregate(
            work_hours=Sum('work_hours'),
            overtime_hours=Sum('overtime_hours')
        )

        # Calculate attendance rate
        attendance_rate = (present_days / total_days * 100) if total_days > 0 else 0

        return {
            'total_days': total_days,
            'present_days': present_days,
            'absent_days': absent_days,
            'late_days': late_days,
            'overtime_days': overtime_days,
            'total_work_hours': total_work_hours['work_hours'] or Decimal('0'),
            'total_overtime_hours': total_work_hours['overtime_hours'] or Decimal('0'),
            'attendance_rate': attendance_rate
        }

    def calculate_transport_costs(self, branch_id, start_date, end_date):
        """Calculate transport costs including company vehicles and employee allowances"""
        # External transport costs (company vehicles)
        transport_monthly_ids = TransportMonthly.objects.filter(
            transport__branch_id=branch_id,
            month__year__gte=start_date.year,
            month__month__gte=start_date.month if start_date.year == timezone.now().year else 1,
            month__year__lte=end_date.year,
            month__month__lte=end_date.month if end_date.year == timezone.now().year else 12
        ).values_list('id', flat=True)

        # Get attendance for these transports within date range
        attendance_costs = TransportAttendance.objects.filter(
            transport_monthly_id__in=transport_monthly_ids,
            date__gte=start_date,
            date__lte=end_date,
            is_present=True
        ).annotate(
            daily_cost=ExpressionWrapper(
                F('transport_monthly__agreed_amount'),
                output_field=DecimalField()
            )
        ).aggregate(
            attendance_total=Sum('daily_cost'),
            fuel_total=Sum('fuel_amount')
        )

        external_transport_cost = (attendance_costs['attendance_total'] or Decimal('0')) + \
                                  (attendance_costs['fuel_total'] or Decimal('0'))

        # Employee transport allowances
        employee_transport_costs = EmployeeTransportAllowance.objects.filter(
            employee__branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        return {
            'external_transport': external_transport_cost,
            'employee_transport': employee_transport_costs,
            'total_transport_costs': external_transport_cost + employee_transport_costs
        }

    def calculate_utility_costs(self, branch_id, start_date, end_date):
        """Calculate utility costs (electricity, water, gas)"""
        utility_costs = {}
        total_utility_cost = Decimal('0')

        # Calculate monthly utility costs by type
        for utility_type, display_name in UtilityType.CHOICES:
            # Get consumption records
            consumptions = DailyUtilityConsumption.objects.filter(
                branch_id=branch_id,
                utility_type=utility_type,
                date__gte=start_date,
                date__lte=end_date
            )

            total_consumption = consumptions.aggregate(total=Sum('consumption'))['total'] or Decimal('0')

            # Get the price for this utility type
            if utility_type == UtilityType.ELECTRICITY:
                price_model = ElectricityConsumption
            elif utility_type == UtilityType.WATER:
                price_model = WaterConsumption
            elif utility_type == UtilityType.GAS:
                price_model = GasConsumption
            else:
                continue

            # Get the latest price for this utility
            latest_price = price_model.objects.filter(
                branch_id=branch_id,
                year__lte=end_date.year,
                month__lte=end_date.month if end_date.year == timezone.now().year else 12
            ).order_by('-year', '-month').first()

            price_per_unit = latest_price.price_per_unit if latest_price else Decimal('0')

            # Calculate cost
            cost = total_consumption * price_per_unit
            utility_costs[utility_type] = {
                'consumption': total_consumption,
                'price_per_unit': price_per_unit,
                'cost': cost
            }

            total_utility_cost += cost

        return {
            'utility_details': utility_costs,
            'total_utility_costs': total_utility_cost
        }

    def calculate_food_costs(self, branch_id, start_date, end_date):
        """Calculate food costs"""
        food_costs = CookedMeal.objects.filter(
            branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('total_cost'))['total'] or Decimal('0')

        return {
            'total_food_costs': food_costs
        }

    def calculate_tax_costs(self, branch_id, start_date, end_date):
        """Calculate tax costs"""
        # Find tax rates applicable during the period
        tax_records = ProfitTax.objects.filter(
            branch_id=branch_id,
            year__gte=start_date.year,
            month__gte=start_date.month if start_date.year == timezone.now().year else 1,
            year__lte=end_date.year,
            month__lte=end_date.month if end_date.year == timezone.now().year else 12
        ).order_by('year', 'month')

        # If no tax records found, return zero
        if not tax_records:
            return {
                'tax_rate': Decimal('0'),
                'total_tax_costs': Decimal('0')
            }

        # Calculate average tax rate for the period
        avg_tax_rate = tax_records.aggregate(avg=Avg('tax_rate'))['avg'] or Decimal('0')

        # For a more accurate calculation, we would need to know the actual profit before tax
        # Here we're using a placeholder calculation
        # In reality, taxes would be calculated based on revenue minus deductible expenses

        # Placeholder for estimated profit before tax
        estimated_profit = Decimal('0')  # This will be calculated later

        # Tax amount as a percentage of estimated profit
        tax_amount = (estimated_profit * avg_tax_rate / 100) if estimated_profit > 0 else Decimal('0')

        return {
            'tax_rate': avg_tax_rate,
            'total_tax_costs': tax_amount,
            # We'll update this value after calculating revenue and expenses
            'placeholder': True
        }

    def calculate_manufacturing_output(self, branch_id, start_date, end_date, usd_rate):
        """Calculate manufacturing output and revenue"""
        # Get order models with production during this period
        production_data = SewigOutputs.objects.filter(
            order_submodel__order_model__order__branch_id=branch_id,
            created_at__date__gte=start_date,
            created_at__date__lte=end_date
        ).select_related('order_submodel__order_model__order', 'order_submodel__order_model')

        total_production = 0
        total_uzs_value = Decimal('0')
        total_usd_value = Decimal('0')

        model_production = {}

        for output in production_data:
            order_model = output.order_submodel.order_model
            order = order_model.order

            # Calculate values
            quantity = output.quantity
            total_production += quantity

            # UZS cost value from rasxod
            uzs_value = Decimal(str(order_model.rasxod or 0)) * quantity
            total_uzs_value += uzs_value

            # USD sales value from price
            usd_value = Decimal(str(order.price or 0)) * quantity / order.quantity  # Prorated per item
            total_usd_value += usd_value

            # Track by model
            model_key = f"{order.name} - {order_model.model.name}"
            if model_key not in model_production:
                model_production[model_key] = {
                    'quantity': 0,
                    'uzs_cost': Decimal('0'),
                    'usd_value': Decimal('0')
                }

            model_production[model_key]['quantity'] += quantity
            model_production[model_key]['uzs_cost'] += uzs_value
            model_production[model_key]['usd_value'] += usd_value

        # Convert USD value to UZS for total revenue
        total_revenue_uzs = total_usd_value * usd_rate

        return {
            'total_production': total_production,
            'total_uzs_cost': total_uzs_value,
            'total_usd_value': total_usd_value,
            'total_revenue_uzs': total_revenue_uzs,
            'model_details': model_production
        }

    def calculate_daily_work_analysis(self, branch_id, start_date, end_date):
        """Analyze daily work performance"""
        # Get daily work records
        daily_work = DailyWork.objects.filter(
            employee__branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        ).select_related('employee', 'tarification')

        total_items = daily_work.aggregate(total=Sum('quantity'))['total'] or 0
        total_employees = daily_work.values('employee').distinct().count()

        # Calculate average items per employee
        avg_items_per_employee = total_items / total_employees if total_employees > 0 else 0

        # Get work by tarification (job type)
        work_by_tarification = {}
        for work in daily_work:
            tarif_name = work.tarification.name
            if tarif_name not in work_by_tarification:
                work_by_tarification[tarif_name] = 0
            work_by_tarification[tarif_name] += work.quantity

        return {
            'total_items_produced': total_items,
            'total_employees_working': total_employees,
            'avg_items_per_employee': avg_items_per_employee,
            'work_by_tarification': work_by_tarification
        }

    def calculate_profitability(self, revenue, expenses):
        """Calculate profitability metrics"""
        total_revenue = revenue.get('total_revenue_uzs', Decimal('0'))
        total_expenses = expenses.get('total_expenses', Decimal('0'))

        profit = total_revenue - total_expenses
        profit_margin = (profit / total_revenue * 100) if total_revenue > 0 else Decimal('0')
        roi = (profit / total_expenses * 100) if total_expenses > 0 else Decimal('0')

        return {
            'total_revenue': total_revenue,
            'total_expenses': total_expenses,
            'profit': profit,
            'profit_margin_percent': profit_margin,
            'roi_percent': roi,
            'is_profitable': profit > 0,
            'status': 'Profitable' if profit > 0 else 'Loss-making'
        }

    def get(self, request):
        """Handle GET request for profitability analysis"""
        # Parse parameters
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            branch_id = request.branch_id  # Assuming this is set by authentication

        period_type = request.query_params.get('period', 'monthly')
        date_str = request.query_params.get('date')

        # Validate period type
        if period_type not in ['daily', 'weekly', 'monthly', 'yearly']:
            return Response({
                'status': 'error',
                'message': 'Invalid period type. Must be daily, weekly, monthly or yearly.'
            }, status=400)

        # Get date range
        start_date, end_date = self.get_date_ranges(period_type, date_str)

        # Get USD rate
        usd_rate = self.get_usd_rate()

        # Calculate all components
        employee_costs = self.calculate_employee_costs(branch_id, start_date, end_date)
        attendance_data = self.calculate_attendance(branch_id, start_date, end_date)
        transport_costs = self.calculate_transport_costs(branch_id, start_date, end_date)
        utility_costs = self.calculate_utility_costs(branch_id, start_date, end_date)
        food_costs = self.calculate_food_costs(branch_id, start_date, end_date)
        daily_work = self.calculate_daily_work_analysis(branch_id, start_date, end_date)

        # Calculate manufacturing output and revenue
        manufacturing_data = self.calculate_manufacturing_output(
            branch_id, start_date, end_date, usd_rate
        )

        # Collect all expenses
        expenses = {
            'employee_costs': employee_costs,
            'transport_costs': transport_costs,
            'utility_costs': utility_costs,
            'food_costs': food_costs,
            'manufacturing_costs': manufacturing_data['total_uzs_cost'],
            'total_expenses': (
                    employee_costs['total_employee_costs'] +
                    transport_costs['total_transport_costs'] +
                    utility_costs['total_utility_costs'] +
                    food_costs['total_food_costs'] +
                    manufacturing_data['total_uzs_cost']
            )
        }

        # Now we can calculate tax based on profit
        tax_data = self.calculate_tax_costs(branch_id, start_date, end_date)
        # Update the tax amount based on the actual profit
        estimated_profit = manufacturing_data['total_revenue_uzs'] - expenses['total_expenses']
        if not tax_data.get('placeholder', False):
            tax_amount = tax_data['total_tax_costs']
        else:
            tax_amount = (estimated_profit * tax_data['tax_rate'] / 100) if estimated_profit > 0 else Decimal('0')

        tax_data['total_tax_costs'] = tax_amount
        tax_data.pop('placeholder', None)

        # Add tax to expenses
        expenses['tax_costs'] = tax_data
        expenses['total_expenses'] += tax_amount

        # Calculate profitability
        profitability = self.calculate_profitability(manufacturing_data, expenses)

        # Prepare branch info
        branch = Branch.objects.get(id=branch_id)
        branch_info = {
            'id': branch.id,
            'name': branch.name,
            'address': branch.address
        }

        # Prepare response
        response_data = {
            'branch': branch_info,
            'period': {
                'type': period_type,
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'usd_rate': usd_rate
            },
            'attendance': attendance_data,
            'daily_work': daily_work,
            'revenue': manufacturing_data,
            'expenses': expenses,
            'profitability': profitability
        }

        return Response({
            'status': 'success',
            'data': response_data
        })


class RentabillikBashoratiView(APIView):
    """
    Tekstil fabrikasining rentabillik bashoratini tahlil qiluvchi view.
    5-10 yillik istiqbol uchun statistik bashorat beradi.
    """
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get_usd_rate(self):
        """Dollar kursini Markaziy Bankdan olish"""
        try:
            response = requests.get('https://cbu.uz/uz/arkhiv-kursov-valyut/json/all/latest/')
            data = response.json()

            for currency in data:
                if currency.get('Ccy') == 'USD':
                    return Decimal(currency.get('Rate'))

            # Agar dollar kursi topilmasa
            return Decimal('12000.00')  # Standart qiymat
        except Exception as e:
            print(f"Dollar kursini olishda xatolik: {str(e)}")
            return Decimal('12000.00')  # API xato berganda standart qiymat

    def get_historical_data(self, branch_id, months_back=24):
        """
        Bashorat qilish uchun o'tgan davr ma'lumotlarini olish.
        O'tgan X oylik ma'lumotlarni qaytaradi.
        """
        today = timezone.now().date()
        start_date = (today - relativedelta(months=months_back)).replace(day=1)

        monthly_data = []

        # Har bir oy uchun ma'lumotlarni yig'ish
        current_date = start_date
        while current_date <= today:
            month_start = current_date
            month_end = (current_date + relativedelta(months=1) - relativedelta(days=1))

            # Ushbu oy uchun ko'rsatkichlarni hisoblash
            month_data = self.calculate_monthly_metrics(branch_id, month_start, month_end)
            month_data['year'] = current_date.year
            month_data['month'] = current_date.month
            month_data['date'] = current_date.strftime('%Y-%m-%d')

            monthly_data.append(month_data)

            # Keyingi oyga o'tish
            current_date = current_date + relativedelta(months=1)

        return monthly_data

    def calculate_monthly_metrics(self, branch_id, start_date, end_date):
        """Har bir oy uchun asosiy ko'rsatkichlarni hisoblash"""
        usd_rate = self.get_usd_rate()

        # Ishlab chiqarish va kirim ma'lumotlari
        production_data = SewigOutputs.objects.filter(
            order_submodel__order_model__order__branch_id=branch_id,
            created_at__date__gte=start_date,
            created_at__date__lte=end_date
        ).select_related('order_submodel__order_model__order', 'order_submodel__order_model')

        total_production = 0
        total_uzs_cost = Decimal('0')
        total_usd_value = Decimal('0')

        for output in production_data:
            order_model = output.order_submodel.order_model
            order = order_model.order

            quantity = output.quantity
            total_production += quantity

            # So'mdagi ishlab chiqarish harajati (rasxod)
            uzs_cost = Decimal(str(order_model.rasxod or 0)) * quantity
            total_uzs_cost += uzs_cost

            # Dollardagi sotish qiymati (price)
            usd_value = Decimal(str(order.price or 0)) * quantity / order.quantity  # Birlik uchun hisoblangan
            total_usd_value += usd_value

        # Dollarni so'mga konvertatsiya qilish
        total_revenue_uzs = total_usd_value * usd_rate

        # Hodimlar maoshi - Salary modelidan
        employees = Employees.objects.filter(branch_id=branch_id)
        employee_ids = employees.values_list('id', flat=True)

        salary_costs = Salary.objects.filter(
            employee_id__in=employee_ids,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        # Bonuslar va mukofotlar
        bonus_costs = Expense.objects.filter(
            branch_id=branch_id,
            expense_date__gte=start_date,
            expense_date__lte=end_date,
            expense_type__in=['BONUS', 'BENEFITS']
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        total_employee_costs = salary_costs + bonus_costs

        # Transport harajatlari - tashqi va ichki transport xarajatlari
        transport_monthly_ids = TransportMonthly.objects.filter(
            transport__branch_id=branch_id,
            month__year=start_date.year,
            month__month=start_date.month
        ).values_list('id', flat=True)

        attendance_costs = TransportAttendance.objects.filter(
            transport_monthly_id__in=transport_monthly_ids,
            date__gte=start_date,
            date__lte=end_date,
            is_present=True
        ).annotate(
            daily_cost=ExpressionWrapper(
                F('transport_monthly__agreed_amount'),
                output_field=DecimalField()
            )
        ).aggregate(
            attendance_total=Sum('daily_cost'),
            fuel_total=Sum('fuel_amount')
        )

        external_transport_cost = (attendance_costs['attendance_total'] or Decimal('0')) + \
                                  (attendance_costs['fuel_total'] or Decimal('0'))

        employee_transport_costs = EmployeeTransportAllowance.objects.filter(
            employee__branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0')

        total_transport_costs = external_transport_cost + employee_transport_costs

        # Kommunal xarajatlar - elektr, suv, gaz
        total_utility_cost = Decimal('0')
        for utility_type, _ in UtilityType.CHOICES:
            consumptions = DailyUtilityConsumption.objects.filter(
                branch_id=branch_id,
                utility_type=utility_type,
                date__gte=start_date,
                date__lte=end_date
            )

            total_consumption = consumptions.aggregate(total=Sum('consumption'))['total'] or Decimal('0')

            # Kommunal turi bo'yicha narxni aniqlash
            if utility_type == UtilityType.ELECTRICITY:
                price_model = ElectricityConsumption
            elif utility_type == UtilityType.WATER:
                price_model = WaterConsumption
            elif utility_type == UtilityType.GAS:
                price_model = GasConsumption
            else:
                continue

            # Ushbu kommunal uchun eng so'nggi narxni olish
            latest_price = price_model.objects.filter(
                branch_id=branch_id,
                year__lte=end_date.year,
                month__lte=end_date.month
            ).order_by('-year', '-month').first()

            price_per_unit = latest_price.price_per_unit if latest_price else Decimal('0')

            # Xarajatni hisoblash
            cost = total_consumption * price_per_unit
            total_utility_cost += cost

        # Ovqatlanish harajatlari
        food_costs = CookedMeal.objects.filter(
            branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        ).aggregate(total=Sum('total_cost'))['total'] or Decimal('0')

        # Soliq xarajatlari
        tax_records = ProfitTax.objects.filter(
            branch_id=branch_id,
            year=start_date.year,
            month=start_date.month
        ).first()

        tax_rate = tax_records.tax_rate if tax_records else Decimal('0')

        # Soliqsiz jami harajatlar
        total_expenses_pre_tax = (
                total_uzs_cost +
                total_employee_costs +
                total_transport_costs +
                total_utility_cost +
                food_costs
        )

        # Soliqgacha foyda
        profit_before_tax = total_revenue_uzs - total_expenses_pre_tax

        # Soliq summasi
        tax_amount = (profit_before_tax * tax_rate / 100) if profit_before_tax > 0 else Decimal('0')

        # Soliqlar bilan jami harajatlar
        total_expenses = total_expenses_pre_tax + tax_amount

        # Sof foyda
        profit = total_revenue_uzs - total_expenses
        profit_margin = (profit / total_revenue_uzs * 100) if total_revenue_uzs > 0 else Decimal('0')

        # Hodimlar unumdorligi
        active_employees = employees.filter(status='WORKING').count()
        productivity_per_employee = total_production / active_employees if active_employees > 0 else 0

        # Davomat ma'lumotlari
        attendance_records = Attendance.objects.filter(
            employee__branch_id=branch_id,
            date__gte=start_date,
            date__lte=end_date
        )

        attendance_rate = (
                attendance_records.filter(status='PRESENT').count() / attendance_records.count() * 100
        ) if attendance_records.count() > 0 else 0

        return {
            'total_production': total_production,
            'total_revenue_uzs': float(total_revenue_uzs),
            'total_expenses': float(total_expenses),
            'profit': float(profit),
            'profit_margin': float(profit_margin),
            'employee_costs': float(total_employee_costs),
            'transport_costs': float(total_transport_costs),
            'utility_costs': float(total_utility_cost),
            'food_costs': float(food_costs),
            'tax_costs': float(tax_amount),
            'manufacturing_costs': float(total_uzs_cost),
            'active_employees': active_employees,
            'productivity_per_employee': productivity_per_employee,
            'attendance_rate': attendance_rate
        }

    def calculate_growth_rates(self, historical_data):
        """
        Asosiy ko'rsatkichlarning o'rtacha oylik o'sish sur'atlarini hisoblash.
        Bu ko'rsatkichlar bashorat qilish uchun ishlatiladi.
        """
        if not historical_data or len(historical_data) < 2:
            # O'sish sur'atlarini hisoblash uchun yetarli ma'lumot yo'q
            return {
                'production_growth': 0.01,  # 1% standart o'sish
                'revenue_growth': 0.02,  # 2% standart o'sish
                'expense_growth': 0.025,  # 2.5% standart o'sish
                'employee_growth': 0.005,  # 0.5% standart o'sish
                'productivity_growth': 0.01  # 1% standart o'sish
            }

    def get(self, request):
        """Rentabillik bashorati uchun GET so'rovini boshqarish"""
        # Parametrlarni o'qib olish
        branch_id = request.query_params.get('branch_id')
        if not branch_id:
            branch_id = getattr(request, 'branch_id', None)  # Autentifikatsiya orqali o'rnatilgan bo'lishi mumkin

        if not branch_id:
            return Response({
                'status': 'xato',
                'xabar': 'Filial IDsi talab qilinadi'
            }, status=400)

        forecast_years = int(request.query_params.get('years', 10))
        history_months = int(request.query_params.get('history_months', 24))

        # Parametrlarni tekshirish
        if forecast_years <= 0 or forecast_years > 20:
            return Response({
                'status': 'xato',
                'xabar': 'Bashorat yillari 1 dan 20 gacha bo\'lishi kerak'
            }, status=400)

        if history_months <= 0:
            return Response({
                'status': 'xato',
                'xabar': 'Tarix oylari ijobiy son bo\'lishi kerak'
            }, status=400)

        try:
            # Tarixiy ma'lumotlarni olish
            historical_data = self.get_historical_data(branch_id, history_months)

            # Bashorat yaratish
            forecast_data = self.generate_forecast(branch_id, historical_data, forecast_years)

            # Tendentsiyalarni tahlil qilish
            trend_analysis = self.analyze_trends(historical_data, forecast_data)

            # Yillik yakun hisobotlarini hisoblash
            historical_yearly = self.calculate_yearly_summaries(historical_data)
            forecast_yearly = self.calculate_yearly_summaries(forecast_data)

            # Filial ma'lumotlarini tayyorlash
            branch = Branch.objects.get(id=branch_id)
            branch_info = {
                'id': branch.id,
                'name': branch.name,
                'address': branch.address
            }

            # Joriy yil statistikasini hisoblash
            current_year = timezone.now().year
            current_month = timezone.now().month

            current_year_data = [d for d in historical_data if d['year'] == current_year]

            # Yil boshidan bugungi kungacha bo'lgan qiymatlarni hisoblash
            ytd_metrics = {
                'total_production': sum(d['total_production'] for d in current_year_data),
                'total_revenue_uzs': sum(d['total_revenue_uzs'] for d in current_year_data),
                'total_expenses': sum(d['total_expenses'] for d in current_year_data),
                'profit': sum(d['profit'] for d in current_year_data)
            }

            # Rentabillik ko'rsatkichlarini hisoblash
            profitability_metrics = {}
            if ytd_metrics['total_revenue_uzs'] > 0:
                profitability_metrics['profit_margin'] = ytd_metrics['profit'] / ytd_metrics['total_revenue_uzs'] * 100
                profitability_metrics['expense_ratio'] = ytd_metrics['total_expenses'] / ytd_metrics[
                    'total_revenue_uzs'] * 100
            else:
                profitability_metrics['profit_margin'] = 0
                profitability_metrics['expense_ratio'] = 0

            # Shuningdek, rentabillik tendensiyasini hisoblash
            if len(historical_yearly) >= 2:
                last_year = historical_yearly[-2] if len(historical_yearly) > 1 and historical_yearly[-1][
                    'year'] == current_year else historical_yearly[-1]

                # O'tgan yil bilan taqqoslash
                profitability_metrics['profit_change_vs_last_year'] = {
                    'amount': ytd_metrics['profit'] - last_year['profit'],
                    'percentage': ((ytd_metrics['profit'] / last_year['profit']) - 1) * 100 if last_year[
                                                                                                   'profit'] != 0 else 0
                }

                profitability_metrics['margin_change_vs_last_year'] = profitability_metrics['profit_margin'] - \
                                                                      last_year['profit_margin']

            # Javob tayyorlash
            response_data = {
                'filial': branch_info,
                'bashorat_davri': {
                    'tarix_oylari': history_months,
                    'bashorat_yillari': forecast_years
                },
                'usd_kursi': float(self.get_usd_rate()),
                'joriy_yil_statistikasi': {
                    'ytd_metrics': ytd_metrics,
                    'profitability_metrics': profitability_metrics
                },
                'tarixiy_malumotlar': {
                    'oylik': historical_data,
                    'yillik': historical_yearly
                },
                'bashorat': {
                    'oylik': forecast_data,
                    'yillik': forecast_yearly
                },
                'trend_tahlili': trend_analysis
            }

            return Response({
                'status': 'muvaffaqiyatli',
                'ma\'lumotlar': response_data
            })

        except Exception as e:
            import traceback
            return Response({
                'status': 'xato',
                'xabar': f'Bashorat qilishda xatolik yuz berdi: {str(e)}',
                'traceback': traceback.format_exc()
            }, status=500)

        # Har bir ko'rsatkich uchun oylik o'sish sur'atlarini hisoblash
        growth_rates = {
            'production_growth': [],
            'revenue_growth': [],
            'expense_growth': [],
            'employee_growth': [],
            'productivity_growth': []
        }

        for i in range(1, len(historical_data)):
            prev_month = historical_data[i - 1]
            current_month = historical_data[i]

            # Ishlab chiqarish o'sish sur'ati
            if prev_month['total_production'] > 0:
                prod_growth = (current_month['total_production'] - prev_month['total_production']) / prev_month[
                    'total_production']
                growth_rates['production_growth'].append(prod_growth)

            # Kirim o'sish sur'ati
            if prev_month['total_revenue_uzs'] > 0:
                rev_growth = (current_month['total_revenue_uzs'] - prev_month['total_revenue_uzs']) / prev_month[
                    'total_revenue_uzs']
                growth_rates['revenue_growth'].append(rev_growth)

            # Harajat o'sish sur'ati
            if prev_month['total_expenses'] > 0:
                exp_growth = (current_month['total_expenses'] - prev_month['total_expenses']) / prev_month[
                    'total_expenses']
                growth_rates['expense_growth'].append(exp_growth)

            # Hodimlar soni o'sish sur'ati
            if prev_month['active_employees'] > 0:
                emp_growth = (current_month['active_employees'] - prev_month['active_employees']) / prev_month[
                    'active_employees']
                growth_rates['employee_growth'].append(emp_growth)

            # Unumdorlik o'sish sur'ati
            if prev_month['productivity_per_employee'] > 0:
                prod_eff_growth = (current_month['productivity_per_employee'] - prev_month[
                    'productivity_per_employee']) / prev_month['productivity_per_employee']
                growth_rates['productivity_growth'].append(prod_eff_growth)

        # O'rtacha o'sish sur'atlarini hisoblash, o'ta yuqori va past qiymatlarni inobatga olmasdan
        avg_growth_rates = {}
        for key, rates in growth_rates.items():
            if rates:
                # Chetki qiymatlarni chiqarib tashlash (o'rtachadan 2 standart og'ishdan ko'p bo'lgan qiymatlar)
                rates_array = np.array(rates)
                mean = np.mean(rates_array)
                std = np.std(rates_array)
                filtered_rates = rates_array[(rates_array > mean - 2 * std) & (rates_array < mean + 2 * std)]

                if len(filtered_rates) > 0:
                    avg_growth_rates[key] = float(np.mean(filtered_rates))
                else:
                    avg_growth_rates[key] = 0.01  # Barcha qiymatlar chetki bo'lsa, standart qiymat
            else:
                avg_growth_rates[key] = 0.01  # Ma'lumot yo'q bo'lsa, standart qiymat

        return avg_growth_rates

    def generate_forecast(self, branch_id, historical_data, forecast_years=10):
        """
        Kelgusi X yil uchun oylik bashorat tayyorlash
        """
        if not historical_data:
            return []

        # Eng oxirgi oy ma'lumotlarini boshlang'ich nuqta sifatida olish
        latest_data = historical_data[-1] if historical_data else None

        if not latest_data:
            # Ma'lumotlar yo'q bo'lsa bo'sh ro'yxat qaytarish
            return []

        # Standart o'sish sur'atlari
        default_growth_rates = {
            'production_growth': 0.01,  # 1% standart o'sish
            'revenue_growth': 0.02,  # 2% standart o'sish
            'expense_growth': 0.025,  # 2.5% standart o'sish
            'employee_growth': 0.005,  # 0.5% standart o'sish
            'productivity_growth': 0.01  # 1% standart o'sish
        }

        try:
            # O'tgan davr ma'lumotlari asosida o'sish sur'atlarini hisoblash
            growth_rates = self.calculate_growth_rates(historical_data)

            # Agar growth_rates None bo'lsa standart qiymatlarni ishlatish
            if growth_rates is None:
                growth_rates = default_growth_rates

            # Barcha kerakli kalitlar mavjudligini tekshirish
            for key, value in default_growth_rates.items():
                if key not in growth_rates:
                    growth_rates[key] = value
        except Exception as e:
            print(f"O'sish sur'atlarini olishda xatolik: {str(e)}")
            # Xatolik yuz berganda standart o'sish sur'atlarini ishlatish
            growth_rates = default_growth_rates

        # Bashoratni eng so'nggi tarixiy ma'lumotdan keyingi oydan boshlash
        last_date = None
        try:
            last_date = datetime.datetime.strptime(latest_data['date'], '%Y-%m-%d')
        except (KeyError, ValueError) as e:
            # Agar date formati noto'g'ri bo'lsa, bugungi kundan boshlash
            print(f"Sana formatini o'qishda xatolik: {str(e)}")
            last_date = datetime.datetime.now()

        forecast_start = (last_date + relativedelta(months=1)).date()

        forecast_data = []
        current_date = forecast_start
        forecast_end = forecast_start + relativedelta(years=forecast_years)

        # Boshlang'ich bashorat qiymatlarini eng so'nggi tarixiy ma'lumotdan olish
        try:
            current_values = {
                'total_production': latest_data.get('total_production', 0),
                'total_revenue_uzs': latest_data.get('total_revenue_uzs', 0),
                'total_expenses': latest_data.get('total_expenses', 0),
                'employee_costs': latest_data.get('employee_costs', 0),
                'transport_costs': latest_data.get('transport_costs', 0),
                'utility_costs': latest_data.get('utility_costs', 0),
                'food_costs': latest_data.get('food_costs', 0),
                'tax_costs': latest_data.get('tax_costs', 0),
                'manufacturing_costs': latest_data.get('manufacturing_costs', 0),
                'active_employees': latest_data.get('active_employees', 1),
                # Nolga bo'lishni oldini olish uchun minimum 1
                'productivity_per_employee': latest_data.get('productivity_per_employee', 0),
                'attendance_rate': latest_data.get('attendance_rate', 95)  # Standart 95% davomat
            }
        except Exception as e:
            print(f"Boshlang'ich qiymatlarni o'rnatishda xatolik: {str(e)}")
            # Standart qiymatlar
            current_values = {
                'total_production': 1000,
                'total_revenue_uzs': 10000000,
                'total_expenses': 8000000,
                'employee_costs': 3000000,
                'transport_costs': 1000000,
                'utility_costs': 500000,
                'food_costs': 500000,
                'tax_costs': 1000000,
                'manufacturing_costs': 2000000,
                'active_employees': 100,
                'productivity_per_employee': 10,
                'attendance_rate': 95
            }

        # Har bir oy uchun bashorat qilish
        while current_date < forecast_end:
            try:
                # O'sish sur'atlarini qo'llash
                new_values = {}

                # Ishlab chiqarish
                new_values['total_production'] = current_values['total_production'] * (
                        1 + growth_rates['production_growth'])

                # Kirim
                new_values['total_revenue_uzs'] = current_values['total_revenue_uzs'] * (
                        1 + growth_rates['revenue_growth'])

                # Har bir toifa bo'yicha harajatlar (barcha harajat toifalari uchun harajat o'sish sur'atini qo'llash)
                expense_growth = growth_rates['expense_growth']
                new_values['employee_costs'] = current_values['employee_costs'] * (1 + expense_growth)
                new_values['transport_costs'] = current_values['transport_costs'] * (1 + expense_growth)
                new_values['utility_costs'] = current_values['utility_costs'] * (1 + expense_growth)
                new_values['food_costs'] = current_values['food_costs'] * (1 + expense_growth)
                new_values['manufacturing_costs'] = current_values['manufacturing_costs'] * (1 + expense_growth)

                # Soliqsiz jami harajatlar
                total_expenses_pre_tax = (
                        new_values['employee_costs'] +
                        new_values['transport_costs'] +
                        new_values['utility_costs'] +
                        new_values['food_costs'] +
                        new_values['manufacturing_costs']
                )

                # Eng so'nggi soliq stavkasini olish
                try:
                    tax_records = ProfitTax.objects.filter(
                        branch_id=branch_id
                    ).order_by('-year', '-month').first()

                    tax_rate = float(tax_records.tax_rate) if tax_records else 15.0  # Standart soliq stavkasi 15%
                except Exception as e:
                    print(f"Soliq stavkasini olishda xatolik: {str(e)}")
                    tax_rate = 15.0  # Standart soliq stavkasi

                # Soliqgacha bo'lgan foyda
                profit_before_tax = new_values['total_revenue_uzs'] - total_expenses_pre_tax

                # Soliq hisobini chiqarish
                new_values['tax_costs'] = max(0, profit_before_tax * (tax_rate / 100))

                # Soliqlari bilan jami harajatlar
                new_values['total_expenses'] = total_expenses_pre_tax + new_values['tax_costs']

                # Foyda
                profit = new_values['total_revenue_uzs'] - new_values['total_expenses']
                profit_margin = (profit / new_values['total_revenue_uzs'] * 100) if new_values[
                                                                                        'total_revenue_uzs'] > 0 else 0

                # Hodimlar va unumdorlik
                new_values['active_employees'] = current_values['active_employees'] * (
                        1 + growth_rates['employee_growth'])
                new_values['productivity_per_employee'] = current_values['productivity_per_employee'] * (
                        1 + growth_rates['productivity_growth'])

                # Davomat ko'rsatkichi (nisbatan barqaror, kichik tebranishlar bilan)
                try:
                    new_values['attendance_rate'] = min(98, current_values['attendance_rate'] * (
                            1 + np.random.normal(0, 0.01)))
                except Exception as e:
                    print(f"Davomat ko'rsatkichini hisoblashda xatolik: {str(e)}")
                    new_values['attendance_rate'] = current_values['attendance_rate']

                # Bashorat ma'lumotlarini yaratish
                forecast_entry = {
                    'year': current_date.year,
                    'month': current_date.month,
                    'date': current_date.strftime('%Y-%m-%d'),
                    'total_production': new_values['total_production'],
                    'total_revenue_uzs': new_values['total_revenue_uzs'],
                    'total_expenses': new_values['total_expenses'],
                    'profit': profit,
                    'profit_margin': profit_margin,
                    'employee_costs': new_values['employee_costs'],
                    'transport_costs': new_values['transport_costs'],
                    'utility_costs': new_values['utility_costs'],
                    'food_costs': new_values['food_costs'],
                    'tax_costs': new_values['tax_costs'],
                    'manufacturing_costs': new_values['manufacturing_costs'],
                    'active_employees': new_values['active_employees'],
                    'productivity_per_employee': new_values['productivity_per_employee'],
                    'attendance_rate': new_values['attendance_rate'],
                    'is_profitable': profit > 0
                }

                forecast_data.append(forecast_entry)

                # Keyingi hisoblash uchun joriy qiymatlarni yangilash
                current_values = new_values.copy()

            except Exception as e:
                print(f"Bashorat qilishda xatolik: {str(e)}")
                # Xatolik yuz berganda bo'sh yozuv qo'shmaslik

            # Keyingi oyga o'tish
            current_date = current_date + relativedelta(months=1)

        return forecast_data

    def calculate_yearly_summaries(self, monthly_data):
        """
        Oylik ma'lumotlarni yillik yakunda jamlash
        """
        yearly_data = {}

        try:
            for month in monthly_data:
                year = month.get('year')
                if not year:
                    continue  # Agar yil ma'lumoti bo'lmasa, keyingi oyga o'tish

                if year not in yearly_data:
                    yearly_data[year] = {
                        'year': year,
                        'total_production': 0,
                        'total_revenue_uzs': 0,
                        'total_expenses': 0,
                        'profit': 0,
                        'employee_costs': 0,
                        'transport_costs': 0,
                        'utility_costs': 0,
                        'food_costs': 0,
                        'tax_costs': 0,
                        'manufacturing_costs': 0,
                        'months_count': 0
                    }

                # Qiymatlarni qo'shish
                yearly_data[year]['total_production'] += month.get('total_production', 0)
                yearly_data[year]['total_revenue_uzs'] += month.get('total_revenue_uzs', 0)
                yearly_data[year]['total_expenses'] += month.get('total_expenses', 0)
                yearly_data[year]['profit'] += month.get('profit', 0)
                yearly_data[year]['employee_costs'] += month.get('employee_costs', 0)
                yearly_data[year]['transport_costs'] += month.get('transport_costs', 0)
                yearly_data[year]['utility_costs'] += month.get('utility_costs', 0)
                yearly_data[year]['food_costs'] += month.get('food_costs', 0)
                yearly_data[year]['tax_costs'] += month.get('tax_costs', 0)
                yearly_data[year]['manufacturing_costs'] += month.get('manufacturing_costs', 0)
                yearly_data[year]['months_count'] += 1

            # O'rtacha qiymatlar va qo'shimcha ko'rsatkichlarni hisoblash
            yearly_summary = []
            for year, data in yearly_data.items():
                # Foyda marjasini hisoblash
                if data['total_revenue_uzs'] > 0:
                    profit_margin = (data['profit'] / data['total_revenue_uzs'] * 100)
                else:
                    profit_margin = 0

                # Harajatlar tarkibini foizlarda hisoblash
                total_expenses = data['total_expenses']
                expense_breakdown = {}

                if total_expenses > 0:
                    expense_breakdown = {
                        'employee_costs_pct': (data['employee_costs'] / total_expenses * 100),
                        'transport_costs_pct': (data['transport_costs'] / total_expenses * 100),
                        'utility_costs_pct': (data['utility_costs'] / total_expenses * 100),
                        'food_costs_pct': (data['food_costs'] / total_expenses * 100),
                        'tax_costs_pct': (data['tax_costs'] / total_expenses * 100),
                        'manufacturing_costs_pct': (data['manufacturing_costs'] / total_expenses * 100)
                    }
                else:
                    # Agar harajatlar 0 bo'lsa, teng taqsimlash
                    expense_breakdown = {
                        'employee_costs_pct': 0,
                        'transport_costs_pct': 0,
                        'utility_costs_pct': 0,
                        'food_costs_pct': 0,
                        'tax_costs_pct': 0,
                        'manufacturing_costs_pct': 0
                    }

                # Hisoblangan qiymatlarni yillik ma'lumotlarga qo'shish
                yearly_summary.append({
                    **data,
                    'profit_margin': profit_margin,
                    'is_profitable': data['profit'] > 0,
                    'expense_breakdown': expense_breakdown
                })

            # Yil bo'yicha saralash
            yearly_summary.sort(key=lambda x: x['year'])

            return yearly_summary
        except Exception as e:
            print(f"Yillik hisobotlarni tayyorlashda xatolik: {str(e)}")
            return []  # Xatolik yuz berganda bo'sh ro'yxat qaytarish

    def analyze_trends(self, historical_data, forecast_data):
        """
        Ma'lumotlardagi tendentsiyalarni tahlil qilish va biznes tavsiyalar berish
        """
        if not historical_data or not forecast_data:
            return {
                'trend_analysis': 'Tendentsiyalarni tahlil qilish uchun yetarli ma\'lumot yo\'q',
                'recommendations': ['Aniq bashorat qilish uchun ko\'proq tarixiy ma\'lumotlar to\'plang']
            }

        try:
            # Tahlil uchun tarixiy va bashorat ma'lumotlarini birlashtirish
            all_data = historical_data + forecast_data

            # Yillik ma'lumotlarni hisoblash
            yearly_data = self.calculate_yearly_summaries(all_data)

            # Asosiy tendentsiyalarni aniqlash
            profit_trend = []
            margin_trend = []
            revenue_trend = []
            expense_trend = []

            for year_data in yearly_data:
                profit_trend.append(year_data.get('profit', 0))
                margin_trend.append(year_data.get('profit_margin', 0))
                revenue_trend.append(year_data.get('total_revenue_uzs', 0))
                expense_trend.append(year_data.get('total_expenses', 0))

            # Tendentsiya yo'nalishlarini hisoblash (imkon bo'lsa oxirgi 3 yil asosida)
            years_to_analyze = min(3, len(yearly_data))
            if years_to_analyze < 1:
                # Yetarli ma'lumot yo'q
                return {
                    'trend_analysis': 'Tendentsiyalarni tahlil qilish uchun yetarli ma\'lumot yo\'q',
                    'recommendations': ['Aniq bashorat qilish uchun ko\'proq tarixiy ma\'lumotlar to\'plang']
                }

            recent_profit_trend = profit_trend[-years_to_analyze:]
            recent_margin_trend = margin_trend[-years_to_analyze:]

            profit_increasing = recent_profit_trend[-1] > recent_profit_trend[0] if recent_profit_trend else False
            margin_increasing = recent_margin_trend[-1] > recent_margin_trend[0] if recent_margin_trend else False

            # Bashorat davri uchun o'rtacha foyda marjasini hisoblash
            forecast_margins = [entry.get('profit_margin', 0) for entry in forecast_data]
            avg_forecast_margin = sum(forecast_margins) / len(forecast_margins) if forecast_margins else 0

            # Uzoq muddatli rentabillik holatini aniqlash
            profitability_status = "Foydali" if avg_forecast_margin > 0 else "Zararda"

            # Tendentsiya kuchini aniqlash
            if len(recent_profit_trend) > 0 and abs(recent_profit_trend[0]) > 0.1:
                profit_trend_strength = "Kuchli" if abs(recent_profit_trend[-1] - recent_profit_trend[0]) / (
                        abs(recent_profit_trend[0]) + 1) > 0.1 else "O'rtacha"
            else:
                profit_trend_strength = "Aniqlanmagan"

            # Rentabillikdagi tebranishlarni tekshirish
            yearly_profitable_count = sum(1 for year in yearly_data if year.get('is_profitable', False))
            stability = "Barqaror" if yearly_profitable_count >= len(yearly_data) * 0.8 else "Tebranuvchi"

            # Eng yuqori foizdagi harajat toifasini aniqlash
            if yearly_data:
                latest_year = yearly_data[-1]
                expense_breakdown = latest_year.get('expense_breakdown', {})
                if expense_breakdown:
                    highest_expense_category = max(expense_breakdown.items(), key=lambda x: x[1])

                    # Tendentsiya tahlilini yaratish
                    expense_category_names = {
                        'employee_costs_pct': 'Hodimlar maoshi',
                        'transport_costs_pct': 'Transport harajatlari',
                        'utility_costs_pct': 'Kommunal xizmatlar',
                        'food_costs_pct': 'Ovqatlanish harajatlari',
                        'tax_costs_pct': 'Soliq to\'lovlari',
                        'manufacturing_costs_pct': 'Ishlab chiqarish harajatlari'
                    }

                    # Eng ko'p xarajat kategoriyasining nomi
                    highest_expense_name = expense_category_names.get(highest_expense_category[0], 'Noma\'lum xarajat')

                    trend_analysis = {
                        'overall_status': f"{profitability_status} {profit_trend_strength.lower()} {stability.lower()} tendensiya bilan",
                        'profit_trend': "O'suvchi" if profit_increasing else "Pasayuvchi",
                        'margin_trend': "Yaxshilanayotgan" if margin_increasing else "Yomonlashayotgan",
                        'average_forecast_margin': avg_forecast_margin,
                        'highest_expense_category': {
                            'category': highest_expense_name,
                            'percentage': highest_expense_category[1]
                        },
                        'long_term_status': "Kompaniya uzoq muddatda foydali bo'lishi kutilmoqda" if avg_forecast_margin > 5 else
                        "Kompaniya uzoq muddatda zarar ko'rish xavfi bor" if avg_forecast_margin < 0 else
                        "Kompaniya uzoq muddatda nolga teng balansda bo'lishi kutilmoqda"
                    }

                    # Tahlil asosida tavsiyalar berish
                    recommendations = []

                    if not profit_increasing:
                        recommendations.append("Rentabillikni oshirish uchun ishlab chiqarish samaradorligini oshirish")

                    if highest_expense_category[
                        1] > 40:  # Agar biron xarajat kategoriyasi umumiy xarajatning 40% dan ko'p bo'lsa
                        recommendations.append(
                            f"{highest_expense_name} xarajatlarini kamaytiring, hozirda umumiy xarajatlarning {highest_expense_category[1]:.1f}% ini tashkil qiladi")

                    if avg_forecast_margin < 10:
                        recommendations.append(
                            "Foyda marjasini oshirish uchun sotish narxini oshirish yoki ishlab chiqarish hajmini ko'paytirish")

                    if avg_forecast_margin < 0:
                        recommendations.append(
                            "Bashorat qilingan salbiy foyda marjalarini bartaraf etish uchun shoshilinch choralar ko'rish zarur")

                    # Hodimlar unumdorligi bo'yicha tavsiyalar - nolga bo'lishni tekshirish bilan
                    try:
                        if any(month.get('productivity_per_employee', 0) < month.get('total_expenses', 0) / (
                                max(month.get('active_employees', 1), 1) * 2000) for month in forecast_data):
                            recommendations.append(
                                "Hodimlarning unumdorligini o'qitish yoki texnologiyani yangilash orqali oshirish")
                    except Exception as e:
                        print(f"Unumdorlik tekshirishda xatolik: {str(e)}")
                        recommendations.append("Hodimlarning unumdorligini oshirish tavsiya etiladi")

                    return {
                        'trend_analysis': trend_analysis,
                        'recommendations': recommendations
                    }

            # Agar harajatlar tuzilishi yoki yil ma'lumotlari bo'lmasa
            return {
                'trend_analysis': {
                    'overall_status': f"{profitability_status} tendensiya bilan",
                    'profit_trend': "O'suvchi" if profit_increasing else "Pasayuvchi",
                    'margin_trend': "Yaxshilanayotgan" if margin_increasing else "Yomonlashayotgan",
                    'average_forecast_margin': avg_forecast_margin,
                    'long_term_status': "Kompaniya uzoq muddatda foydali bo'lishi kutilmoqda" if avg_forecast_margin > 5 else
                    "Kompaniya uzoq muddatda zarar ko'rish xavfi bor" if avg_forecast_margin < 0 else
                    "Kompaniya uzoq muddatda nolga teng balansda bo'lishi kutilmoqda"
                },
                'recommendations': [
                    "Rentabillikni oshirish uchun xarajatlarni optimallashtirish",
                    "Foyda marjasini oshirish uchun narxlarni ko'rib chiqish",
                    "Unumdorlikni oshirish uchun ishlab chiqarish jarayonlarini takomillashtirish"
                ]
            }
        except Exception as e:
            print(f"Tendensiyalarni tahlil qilishda xatolik: {str(e)}")
            return {
                'trend_analysis': 'Tendentsiyalarni tahlil qilishda xatolik yuz berdi',
                'recommendations': ['Ma\'lumotlar sifatini tekshiring va qayta urinib ko\'ring']
            }
