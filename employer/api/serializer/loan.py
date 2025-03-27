from rest_framework import serializers

from employer.models.salary import EmployeeLoan, LoanRepayment


class EmployeeLoanSerializer(serializers.ModelSerializer):
    """Xodim qarz ma'lumotlari uchun serializer"""
    employee_name = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    repayment_method_display = serializers.SerializerMethodField()
    due_date_formatted = serializers.SerializerMethodField()
    loan_date_formatted = serializers.SerializerMethodField()
    currency = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeLoan
        fields = [
            'id', 'employee', 'employee_name', 'amount', 'status', 'status_display',
            'repayment_method', 'repayment_method_display', 'loan_date', 'loan_date_formatted',
            'due_date', 'due_date_formatted', 'description', 'paid_amount', 'remaining_amount',
            'currency'
        ]

    def get_employee_name(self, obj):
        return obj.employee.name if obj.employee else None

    def get_status_display(self, obj):
        return obj.get_status_display()

    def get_repayment_method_display(self, obj):
        return dict(obj.REPAYMENT_METHODS).get(obj.repayment_method)

    def get_due_date_formatted(self, obj):
        return obj.due_date.strftime('%d.%m.%Y') if obj.due_date else None

    def get_loan_date_formatted(self, obj):
        return obj.loan_date.strftime('%d.%m.%Y %H:%M') if obj.loan_date else None

    def get_currency(self, obj):
        return obj.expense.currency if obj.expense else 'UZS'


class LoanRepaymentSerializer(serializers.ModelSerializer):
    """Qarz to'lovlari uchun serializer"""
    payment_type_display = serializers.SerializerMethodField()
    payment_date_formatted = serializers.SerializerMethodField()
    loan_employee_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LoanRepayment
        fields = [
            'id', 'loan', 'loan_employee_name', 'amount', 'payment_type', 'payment_type_display',
            'payment_date', 'payment_date_formatted', 'description', 'income',
            'created_by', 'created_by_name', 'created_at'
        ]

    def get_payment_type_display(self, obj):
        return dict(obj.PAYMENT_TYPES).get(obj.payment_type)

    def get_payment_date_formatted(self, obj):
        return obj.payment_date.strftime('%d.%m.%Y %H:%M') if obj.payment_date else None

    def get_loan_employee_name(self, obj):
        return obj.loan.employee.name if obj.loan and obj.loan.employee else None

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None