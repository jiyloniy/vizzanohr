from rest_framework import serializers

from employer.models.salary import Expense, Income


class ExpenseSerializer(serializers.ModelSerializer):
    income_source_name = serializers.SerializerMethodField()
    recipient_employee_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()
    expense_type_display = serializers.SerializerMethodField()
    currency_display = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            'id', 'expense_type', 'expense_type_display', 'amount', 'currency',
            'currency_display', 'uzs_equivalent', 'exchange_rate', 'branch', 'income_source',
            'income_source_name', 'order_model', 'recipient_employee', 'recipient_employee_name',
            'expense_date', 'recipient', 'description', 'reference_number', 'created_by',
            'created_by_name', 'approved_by', 'approved_by_name', 'updated_by',
            'updated_by_name', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_income_source_name(self, obj):
        if obj.income_source:
            income_type_display = dict(Income.INCOME_TYPES).get(obj.income_source.income_type)
            return f"{income_type_display} - {obj.income_source.reference_number}"
        return None

    def get_recipient_employee_name(self, obj):
        if obj.recipient_employee:
            return obj.recipient_employee.name
        return None

    def get_created_by_name(self, obj):
        if obj.created_by:
            return obj.created_by.name
        return None

    def get_approved_by_name(self, obj):
        if obj.approved_by:
            return obj.approved_by.name
        return None

    def get_updated_by_name(self, obj):
        if obj.updated_by:
            return obj.updated_by.name
        return None

    def get_expense_type_display(self, obj):
        return dict(Expense.EXPENSE_TYPES).get(obj.expense_type)

    def get_currency_display(self, obj):
        return dict(Expense.CURRENCY_CHOICES).get(obj.currency)

    def validate(self, data):
        # Ensure either recipient or recipient_employee is provided
        if not data.get('recipient') and not data.get('recipient_employee'):
            raise serializers.ValidationError("Either recipient or recipient_employee must be provided")

        # If currency is USD, ensure exchange_rate is provided
        if data.get('currency') == 'USD' and not data.get('exchange_rate'):
            raise serializers.ValidationError("USD chiqimi uchun valyuta kursi (exchange_rate) kiritilishi shart")

        # Validate income source exists and has enough funds
        income_source = data.get('income_source')
        # if income_source:
        #     amount = data.get('uzs_equivalent')
        #     if amount and income_source.remaining_amount < amount:
        #         raise serializers.ValidationError(
        #             f"Kirim manbasida yetarli mablag' yo'q. Mavjud: {income_source.remaining_amount}, Kerak: {amount}"
        #         )

        return data


class ExpenseListSerializer(serializers.ModelSerializer):
    """A simpler serializer for listing expenses"""
    income_source_reference = serializers.SerializerMethodField()
    recipient_name = serializers.SerializerMethodField()
    expense_type_display = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = [
            'id', 'expense_type', 'expense_type_display', 'amount', 'currency',
            'uzs_equivalent', 'income_source', 'income_source_reference',
            'expense_date', 'recipient', 'recipient_name', 'description', 'created_at'
        ]

    def get_income_source_reference(self, obj):
        if obj.income_source:
            return obj.income_source.reference_number
        return None

    def get_recipient_name(self, obj):
        if obj.recipient_employee:
            return obj.recipient_employee.name
        return obj.recipient

    def get_expense_type_display(self, obj):
        return dict(Expense.EXPENSE_TYPES).get(obj.expense_type)


class ExpenseDetailSerializer(ExpenseSerializer):
    """More detailed serializer for single expense view"""
    branch_name = serializers.SerializerMethodField()
    order_model_details = serializers.SerializerMethodField()

    class Meta(ExpenseSerializer.Meta):
        fields = ExpenseSerializer.Meta.fields + ['branch_name', 'order_model_details']

    def get_branch_name(self, obj):
        if obj.branch:
            return obj.branch.name
        return None

    def get_order_model_details(self, obj):
        if obj.order_model:
            return {
                'id': obj.order_model.id,
                'name': obj.order_model.order.name if obj.order_model.order else '',
                'model': obj.order_model.model.name if obj.order_model.model else '',
            }
        return None
