from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers

from employer.api.serializer.employee import EmployeerSer2
from employer.models.salary import EmployeeBalance, OrderModelBalance
from employer.models.salary import Income, Expense, SalaryPayment, TransferToEmployee, \
    TransferDistribution, EmployeeLoan


class IncomeSerializer(serializers.ModelSerializer):
    """
    Income modelining asosiy serialize qilish uchun serializer
    """
    income_type_display = serializers.SerializerMethodField()
    currency_display = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()
    branch_name = serializers.SerializerMethodField()
    order_name = serializers.SerializerMethodField()

    class Meta:
        model = Income
        fields = '__all__'
        read_only_fields = ('is_fully_spent', 'created_at', 'updated_at')

    def get_income_type_display(self, obj):
        return dict(Income.INCOME_TYPES).get(obj.income_type, '')

    def get_currency_display(self, obj):
        return dict(Income.CURRENCY_CHOICES).get(obj.currency, '')

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None

    def get_updated_by_name(self, obj):
        return obj.updated_by.name if obj.updated_by else None

    def get_branch_name(self, obj):
        return obj.branch.name if obj.branch else None

    def get_order_name(self, obj: Income):
        return obj.order.order.name if obj.order else None

    def validate(self, data):
        """
        Umumiy validatsiya
        """
        # Kirim sanasi kelajakda bo'lmasligi kerak
        print(data['income_date'])
        # if 'income_date' in data and data['income_date'] > timezone.now().date():
        #     raise serializers.ValidationError("Kirim sanasi kelajakda bo'lishi mumkin emas.")
        print('birnima')
        # Manfiy summa bo'lmasligi kerak
        if 'amount' in data and data['amount'] <= 0:
            raise serializers.ValidationError("Kirim summasi 0 dan katta bo'lishi kerak.")

        # USD pul birligi bo'lsa kurs ko'rsatilishi kerak
        if data.get('currency') == 'USD' and not data.get('exchange_rate'):
            raise serializers.ValidationError("USD pul birligi uchun valyuta kursi ko'rsatilishi shart.")

        # USD pul birligi bo'lsa kurs musbat bo'lishi kerak
        if data.get('currency') == 'USD' and data.get('exchange_rate', 0) <= 0:
            raise serializers.ValidationError("Valyuta kursi 0 dan katta bo'lishi kerak.")

        # UZS ekvivalentini hisoblash
        if data.get('currency') == 'USD' and 'amount' in data and 'exchange_rate' in data:
            data['uzs_equivalent'] = data['amount'] * data['exchange_rate']
        elif data.get('currency') == 'UZS' and 'amount' in data:
            data['uzs_equivalent'] = data['amount']

        # Qolgan summani boshlang'ich holatda to'liq summaga teng qilish
        if 'uzs_equivalent' in data and not self.instance:
            data['remaining_amount'] = data['uzs_equivalent']
        print(data)
        return data

    def validate_income_type(self, value):
        """
        Kirim turini tekshirish
        """
        valid_types = [choice[0] for choice in Income.INCOME_TYPES]
        if value not in valid_types:
            raise serializers.ValidationError(f"Noto'g'ri kirim turi. Mumkin bo'lgan turlar: {', '.join(valid_types)}")
        return value

    def validate_currency(self, value):
        """
        Valyuta turini tekshirish
        """
        valid_currencies = [choice[0] for choice in Income.CURRENCY_CHOICES]
        if value not in valid_currencies:
            raise serializers.ValidationError(
                f"Noto'g'ri valyuta turi. Mumkin bo'lgan turlar: {', '.join(valid_currencies)}")
        return value

    def validate_amount(self, value):
        """
        Summa validatsiyasi
        """
        if value <= 0:
            raise serializers.ValidationError("Summa noldan katta bo'lishi kerak.")
        return value

    def validate_remaining_amount(self, value):
        """
        Qoldiq summa validatsiyasi
        """
        # Yangi kirim yaratilayotganda bu maydon to'ldirilib qo'yiladi
        if not self.instance:
            return value

        # Mavjud kirim uchun qolgan summa manfiy bo'lmasligi kerak
        if value < 0:
            raise serializers.ValidationError("Qolgan summa manfiy bo'lishi mumkin emas.")

        # Agar chiqimlar bo'lsa, qolgan summani o'zgartirish mumkin emas
        if self.instance:
            existing_expenses = Expense.objects.filter(income_source=self.instance)
            if existing_expenses.exists():
                total_spent = existing_expenses.aggregate(total=Sum('uzs_equivalent'))['total'] or 0
                expected_remaining = self.instance.uzs_equivalent - total_spent

                if value != expected_remaining:
                    raise serializers.ValidationError(
                        "Qolgan summa o'zgartirilishi mumkin emas. Chiqimlar mavjud bo'lgani uchun bu qiymat avtomatik hisoblanadi."
                    )

        return value

    def validate_exchange_rate(self, value):
        """
        Valyuta kursi validatsiyasi
        """
        if value <= 0:
            raise serializers.ValidationError("Valyuta kursi noldan katta bo'lishi kerak.")
        return value

    def create(self, validated_data):
        """
        Yangi kirim yaratish
        """
        # Agar qolgan summa berilmagan bo'lsa, UZS ekvivalentiga teng qilish
        if 'remaining_amount' not in validated_data and 'uzs_equivalent' in validated_data:
            validated_data['remaining_amount'] = validated_data['uzs_equivalent']

        # is_fully_spent ni boshlang'ich holatda False qilish
        validated_data['is_fully_spent'] = False

        return super().create(validated_data)

    def update(self, instance, validated_data):
        """
        Kirimni yangilash
        """
        # Chiqimlar mavjudligini tekshirish
        has_expenses = Expense.objects.filter(income_source=instance).exists()

        if has_expenses:
            # Agar chiqimlar bo'lsa, faqat ba'zi maydonlarni o'zgartirish mumkin
            allowed_fields = ['description', 'reference_number', 'updated_by']
            for field in list(validated_data.keys()):
                if field not in allowed_fields:
                    validated_data.pop(field, None)

            if not validated_data:
                raise serializers.ValidationError(
                    "Bu kirim allaqachon ishlatilgan. Faqat izoh va hujjat raqamini o'zgartirish mumkin."
                )
        else:
            # Chiqimlar bo'lmasa, qolgan summani yangilash
            if 'uzs_equivalent' in validated_data:
                validated_data['remaining_amount'] = validated_data['uzs_equivalent']
                validated_data['is_fully_spent'] = False

        return super().update(instance, validated_data)


class IncomeDetailSerializer(IncomeSerializer):
    """
    Income modelining batafsil ma'lumotlar bilan serialize qilish uchun serializer
    """

    class Meta(IncomeSerializer.Meta):
        fields = '__all__'
        read_only_fields = ('is_fully_spent', 'created_at', 'updated_at')

    def to_representation(self, instance):
        """
        Qo'shimcha ma'lumotlarni qo'shish
        """
        representation = super().to_representation(instance)

        # Qo'shimcha ma'lumotlar qo'shish
        representation['total_expenses'] = Expense.objects.filter(
            income_source=instance
        ).aggregate(total=Sum('uzs_equivalent'))['total'] or 0

        representation['expense_count'] = Expense.objects.filter(
            income_source=instance
        ).count()

        representation['has_expenses'] = representation['expense_count'] > 0

        # Kirim turini ko'rsatuvchi bayroq qo'shish
        representation['is_order_payment'] = instance.income_type == 'ORDER_PAYMENT'
        representation['is_investment'] = instance.income_type == 'INVESTMENT'
        representation['is_loan'] = instance.income_type == 'LOAN'

        return representation


class ExpenseSerializer(serializers.ModelSerializer):
    """
    Expense modelini serialize qilish uchun serializer
    """
    expense_type_display = serializers.SerializerMethodField()
    currency_display = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()
    recipient_employee_name = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at')

    def get_expense_type_display(self, obj):
        return dict(Expense.EXPENSE_TYPES).get(obj.expense_type, '')

    def get_currency_display(self, obj):
        return dict(Expense.CURRENCY_CHOICES).get(obj.currency, '')

    def get_created_by_name(self, obj):
        return obj.created_by.name if obj.created_by else None

    def get_recipient_employee_name(self, obj):
        return obj.recipient_employee.name if obj.recipient_employee else None

    def validate(self, data):
        """
        Umumiy validatsiya
        """
        # Chiqim sanasi kelajakda bo'lmasligi kerak
        if 'expense_date' in data and data['expense_date'] > timezone.now():
            raise serializers.ValidationError("Chiqim sanasi kelajakda bo'lishi mumkin emas.")

        # Manfiy summa bo'lmasligi kerak
        if 'amount' in data and data['amount'] <= 0:
            raise serializers.ValidationError("Chiqim summasi 0 dan katta bo'lishi kerak.")

        # USD pul birligi bo'lsa kurs ko'rsatilishi kerak
        if data.get('currency') == 'USD' and not data.get('exchange_rate'):
            raise serializers.ValidationError("USD pul birligi uchun valyuta kursi ko'rsatilishi shart.")

        # UZS ekvivalentini hisoblash
        if data.get('currency') == 'USD' and 'amount' in data and 'exchange_rate' in data:
            data['uzs_equivalent'] = data['amount'] * data['exchange_rate']
        elif data.get('currency') == 'UZS' and 'amount' in data:
            data['uzs_equivalent'] = data['amount']

        # Kirim manbayida yetarli mablag' borligini tekshirish
        if 'income_source' in data and 'uzs_equivalent' in data and not self.instance:
            income = data['income_source']
            amount = data['uzs_equivalent']

            if income.remaining_amount < amount:
                raise serializers.ValidationError(
                    f"Kirim manbayida yetarli mablag' yo'q. Mavjud: {income.remaining_amount}, Kerak: {amount}"
                )

        # Alohida validatsiyalar
        if data.get('expense_type') in ['SALARY', 'BONUS', 'ADVANCE']:
            # Ish haqqi, bonus yoki avans uchun xodim ko'rsatilishi kerak
            if not data.get('recipient_employee'):
                raise serializers.ValidationError("Ish haqqi, bonus yoki avans uchun xodim ko'rsatilishi shart.")
        print(data)
        return data


class SalaryPaymentSerializer(serializers.ModelSerializer):
    """
    Maosh to'lovlari uchun serializer
    """
    payment_type_display = serializers.SerializerMethodField()
    period_type_display = serializers.SerializerMethodField()
    employee_name = serializers.SerializerMethodField()

    class Meta:
        model = SalaryPayment
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at')

    def get_payment_type_display(self, obj):
        return dict(SalaryPayment.PAYMENT_TYPES).get(obj.payment_type, '')

    def get_period_type_display(self, obj):
        return dict(SalaryPayment.PAYMENT_PERIOD_TYPES).get(obj.period_type, '')

    def get_employee_name(self, obj):
        return obj.employee.name if obj.employee else None

    def validate(self, data):
        """
        Umumiy validatsiya
        """
        # To'lov sanasi kelajakda bo'lmasligi kerak
        if 'payment_date' in data and data['payment_date'] > timezone.now():
            raise serializers.ValidationError("To'lov sanasi kelajakda bo'lishi mumkin emas.")

        # Manfiy summa bo'lmasligi kerak
        if 'amount' in data and data['amount'] <= 0:
            raise serializers.ValidationError("To'lov summasi 0 dan katta bo'lishi kerak.")

        # Davr turi va tegishli maydonlarni tekshirish
        period_type = data.get('period_type')
        if period_type == 'MONTHLY':
            if not data.get('month') or not data.get('year'):
                raise serializers.ValidationError("Oylik davr uchun oy va yil ko'rsatilishi shart.")
        elif period_type == 'CUSTOM':
            if not data.get('period_start') or not data.get('period_end'):
                raise serializers.ValidationError(
                    "Maxsus davr uchun boshlanish va tugash sanalari ko'rsatilishi shart.")

            if data.get('period_start') and data.get('period_end') and data['period_start'] > data['period_end']:
                raise serializers.ValidationError("Davr boshlanishi davr tugashidan oldin bo'lishi kerak.")

        return data


class TransferToEmployeeSerializer(serializers.ModelSerializer):
    """
    Xodimga o'tkazma uchun serializer
    """
    sender_name = serializers.SerializerMethodField()
    recipient_name = serializers.SerializerMethodField()

    class Meta:
        model = TransferToEmployee
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at', 'is_distributed', 'distributed_amount')

    def get_sender_name(self, obj):
        return obj.sender.name if obj.sender else None

    def get_recipient_name(self, obj):
        return obj.recipient.name if obj.recipient else None

    def validate(self, data):
        """
        Umumiy validatsiya
        """
        # O'tkazma sanasi kelajakda bo'lmasligi kerak
        if 'transfer_date' in data and data['transfer_date'] > timezone.now():
            raise serializers.ValidationError("O'tkazma sanasi kelajakda bo'lishi mumkin emas.")

        # Manfiy summa bo'lmasligi kerak
        if 'amount' in data and data['amount'] <= 0:
            raise serializers.ValidationError("O'tkazma summasi 0 dan katta bo'lishi kerak.")

        # Jo'natuvchi va qabul qiluvchi bir xil bo'lmasligi kerak
        if data.get('sender') and data.get('recipient') and data['sender'] == data['recipient']:
            raise serializers.ValidationError("Jo'natuvchi va qabul qiluvchi bir xil bo'lishi mumkin emas.")

        return data


class TransferDistributionSerializer(serializers.ModelSerializer):
    """
    O'tkazma taqsimoti uchun serializer
    """
    recipient_name = serializers.SerializerMethodField()

    class Meta:
        model = TransferDistribution
        fields = '__all__'
        read_only_fields = ('created_at', 'updated_at')

    def get_recipient_name(self, obj):
        return obj.recipient.name if obj.recipient else None

    def validate(self, data):
        """
        Umumiy validatsiya
        """
        # Taqsimlash sanasi kelajakda bo'lmasligi kerak
        if 'distribution_date' in data and data['distribution_date'] > timezone.now():
            raise serializers.ValidationError("Taqsimlash sanasi kelajakda bo'lishi mumkin emas.")

        # Manfiy summa bo'lmasligi kerak
        if 'amount' in data and data['amount'] <= 0:
            raise serializers.ValidationError("Taqsimlash summasi 0 dan katta bo'lishi kerak.")

        # O'tkazmada yetarli mablag' borligini tekshirish
        if 'transfer' in data and 'amount' in data and not self.instance:
            transfer = data['transfer']
            amount = data['amount']

            # Allaqachon taqsimlangan summani hisoblash
            distributed = TransferDistribution.objects.filter(transfer=transfer).aggregate(
                total=Sum('amount'))['total'] or 0

            # Yangi taqsimot uchun
            if not self.instance:
                # Qolgan mablag'
                remaining = transfer.amount - distributed

                if amount > remaining:
                    raise serializers.ValidationError(
                        f"O'tkazmada yetarli mablag' yo'q. Mavjud: {remaining}, Kerak: {amount}"
                    )
            # Mavjud taqsimotni yangilash uchun
            else:
                # Joriy taqsimot summasini hisobdan chiqarish
                distributed -= self.instance.amount
                # Qolgan mablag'
                remaining = transfer.amount - distributed

                if amount > remaining:
                    raise serializers.ValidationError(
                        f"O'tkazmada yetarli mablag' yo'q. Mavjud: {remaining}, Kerak: {amount}"
                    )

        # Qabul qiluvchi o'tkazmaning qabul qiluvchisidan farqli bo'lishi kerak
        if 'transfer' in data and 'recipient' in data:
            transfer = data['transfer']
            recipient = data['recipient']

            if transfer.recipient == recipient:
                raise serializers.ValidationError(
                    "Taqsimot qabul qiluvchisi o'tkazmaning qabul qiluvchisi bilan bir xil bo'lishi mumkin emas."
                )

        return data


class EmployeeLoanSerializer(serializers.ModelSerializer):
    employee_details = EmployeerSer2(source='employee', read_only=True)
    created_by_details = EmployeerSer2(source='created_by', read_only=True)
    due_date_formatted = serializers.SerializerMethodField()
    loan_date_formatted = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeLoan
        fields = '__all__'
        read_only_fields = ('paid_amount', 'remaining_amount', 'status')

    def get_due_date_formatted(self, obj):
        if obj.due_date:
            return obj.due_date.strftime('%d.%m.%Y')
        return None

    def get_loan_date_formatted(self, obj):
        if obj.loan_date:
            return obj.loan_date.strftime('%d.%m.%Y')
        return None

    def get_status_display(self, obj):
        status_map = {
            'ACTIVE': 'Faol',
            'PARTIALLY_PAID': 'Qisman to\'langan',
            'PAID': 'To\'langan',
            'CANCELLED': 'Bekor qilingan'
        }
        return status_map.get(obj.status, obj.status)


class EmployeeBalanceSerializer(serializers.ModelSerializer):
    """Employee Balance information serializer"""
    employee_name = serializers.CharField(source='employee.name')
    employee_phone = serializers.CharField(source='employee.phone')
    department_name = serializers.SerializerMethodField()
    group_name = serializers.SerializerMethodField()
    total_salary_earned = serializers.DecimalField(max_digits=15, decimal_places=2)
    total_salary_paid = serializers.DecimalField(max_digits=15, decimal_places=2)
    total_advances = serializers.DecimalField(max_digits=15, decimal_places=2)
    current_debt = serializers.DecimalField(max_digits=15, decimal_places=2)

    class Meta:
        model = EmployeeBalance
        fields = [
            'employee_name',
            'employee_phone',
            'department_name',
            'group_name',
            'total_earned',
            'total_paid',
            'total_salary_earned',
            'total_salary_paid',
            'total_advances',
            'current_balance',
            'current_debt',
            'last_updated'
        ]

    def get_department_name(self, obj):
        """Get department name if available"""
        return obj.employee.department.name if obj.employee.department else None

    def get_group_name(self, obj):
        """Get group name if available"""
        return obj.employee.group.name if obj.employee.group else None

class OrderModelBalanceSerializer(serializers.ModelSerializer):
    """Serializer for OrderModelBalance with additional order model information"""
    model_name = serializers.SerializerMethodField()
    order_name = serializers.SerializerMethodField()
    budget_utilization_percent = serializers.SerializerMethodField()
    expense_count = serializers.SerializerMethodField()

    class Meta:
        model = OrderModelBalance
        fields = [
            'id', 'model_name', 'order_name', 'initial_budget', 'remaining_balance',
            'budget_utilization_percent', 'expense_count', 'last_updated'
        ]

    def get_model_name(self, obj):
        """Get the order model name"""
        model = obj.order_model
        if hasattr(model, 'model') and model.model:
            return model.model.name
        return f"Model #{model.id}"

    def get_order_name(self, obj):
        """Get the parent order name"""
        if hasattr(obj.order_model, 'order') and obj.order_model.order:
            return obj.order_model.order.name
        return f"Order #{obj.order_model.order_id}"

    def get_budget_utilization_percent(self, obj):
        """Calculate what percentage of the budget has been used"""
        if obj.initial_budget == 0:
            return 0

        used_budget = obj.initial_budget - obj.remaining_balance
        return round((used_budget / obj.initial_budget) * 100, 2)

    def get_expense_count(self, obj):
        """Get the number of expenses for this order model"""
        return OrderModelSalaryPayment.objects.filter(order_model=obj.order_model).count()
