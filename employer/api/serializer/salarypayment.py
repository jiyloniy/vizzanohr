from django.db.models import Sum
from rest_framework import serializers

from employer.models.models import Employees
from employer.models.salary import SalaryPaymentDetail, Salary, SalaryPayment, EmployeeAdvance, Income, Expense


class EmployeeSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()

    class Meta:
        model = Employees
        fields = ['id', 'name', 'type', 'position', 'balance']

    def get_balance(self, obj):
        """To'lanmagan maosh summasini hisoblash"""
        return Salary.objects.filter(employee=obj, paid=False).aggregate(total=Sum('amount'))['total'] or 0


class SalaryPaymentDetailSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalaryPaymentDetail
        fields = '__all__'


class SalaryPaymentSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SalaryPayment
        fields = '__all__'

    def get_employee_name(self, obj):
        return obj.employee.name if obj.employee else None

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None

    def create(self, validated_data):
        """SalaryPayment yaratish"""
        payment = super().create(validated_data)

        # Qo'shimcha ishlar, masalan, kunlik maoshlarni to'langan deb belgilash
        if 'salary_details' in self.initial_data:
            for detail in self.initial_data['salary_details']:
                salary_id = detail.get('salary_id')
                paid_amount = detail.get('paid_amount')

                if not salary_id or not paid_amount:
                    continue

                try:
                    salary = Salary.objects.get(id=salary_id, employee=payment.employee)

                    # To'lov tafsilotini yaratish
                    SalaryPaymentDetail.objects.create(
                        salary_payment=payment,
                        salary=salary,
                        paid_amount=paid_amount,
                        created_by=payment.created_by
                    )

                    # Maoshni to'langan deb belgilash
                    salary.paid = True
                    salary.save()
                except Salary.DoesNotExist:
                    pass

        return payment


class EmployeeAdvanceSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeAdvance
        fields = '__all__'

    def get_employee_name(self, obj):
        return obj.employee.name if obj.employee else None

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None


class IncomeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Income
        fields = ['id', 'income_type', 'amount', 'currency', 'reference_number', 'income_date', 'remaining_amount']


class ExpenseSerializer(serializers.ModelSerializer):
    recipient_employee_name = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = '__all__'

    def get_recipient_employee_name(self, obj):
        return obj.recipient_employee.name if obj.recipient_employee else None

    def create(self, validated_data):
        """Chiqim yaratish"""
        expense = super().create(validated_data)

        # Income source'ning qolgan summasini yangilash
        expense.income_source.remaining_amount -= expense.uzs_equivalent
        if expense.income_source.remaining_amount <= 0:
            expense.income_source.is_fully_spent = True
        expense.income_source.save(update_fields=['remaining_amount', 'is_fully_spent'])

        return expense
