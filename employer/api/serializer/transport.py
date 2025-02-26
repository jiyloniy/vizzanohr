from datetime import datetime

from rest_framework import serializers

from employer.models.Transport import Month, Transport, TransportMonthly, TransportAttendance, TransportPayment
from employer.models.models import Branch


class MonthSerializer(serializers.ModelSerializer):
    """Oylar uchun serializer"""
    month_name = serializers.SerializerMethodField()
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all())

    class Meta:
        model = Month
        fields = ['id', 'year', 'month', 'month_name', 'is_closed', 'created_at', 'updated_at', 'branch']
        read_only_fields = ['created_at', 'updated_at']

    def get_month_name(self, obj):
        """Oy raqamini nomga o'girish"""
        month_names = {
            1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
            5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
            9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
        }
        return month_names.get(obj.month)

    def validate(self, data):
        """Oy va yil juftligi noyob bo'lishi kerak"""
        year = data.get('year')
        month = data.get('month')
        branch = data.get('branch_id')

        if self.instance is None:
            # Yangi yaratilayotganda tekshirish
            if Month.objects.filter(year=year, month=month, branch=branch).exists():
                raise serializers.ValidationError(f"{month}-{year} oy allaqachon mavjud")
        else:
            # Yangilanayotganda tekshirish
            if Month.objects.exclude(pk=self.instance.pk).filter(year=year, month=month, branch=branch).exists():
                raise serializers.ValidationError(f"{month}-{year} oy allaqachon mavjud")

        return data

    def create(self, validated_data):
        """Yangi oy yaratish"""
        print(validated_data)
        return Month.objects.create(**validated_data)


class TransportSerializer(serializers.ModelSerializer):
    """Transportlar uchun serializer"""
    branch_name = serializers.ReadOnlyField(source='branch.name')

    class Meta:
        model = Transport
        fields = [
            'id', 'name', 'state_number', 'driver_name', 'phone', 'region',
            'capacity', 'branch', 'branch_name', 'is_active',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at', 'branch_name']

    def validate_state_number(self, value):
        """Davlat raqami noyob bo'lishi kerak"""
        if self.instance is None:  # Yangi transport yaratilayotganda
            if Transport.objects.filter(state_number=value).exists():
                raise serializers.ValidationError("Bu davlat raqami boshqa transportda mavjud")
        else:  # Transport yangilanayotganda
            if Transport.objects.exclude(pk=self.instance.pk).filter(state_number=value).exists():
                raise serializers.ValidationError("Bu davlat raqami boshqa transportda mavjud")
        return value

    def validate_capacity(self, value):
        """Sig'im musbat son bo'lishi kerak"""
        if value < 0:
            raise serializers.ValidationError("Sig'im musbat son bo'lishi kerak")
        return value


class TransportMonthlySerializer(serializers.ModelSerializer):
    """Transport oylik ma'lumotlari uchun serializer"""
    transport_detail = serializers.SerializerMethodField()
    month_detail = serializers.SerializerMethodField()
    remaining_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    attendance_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = TransportMonthly
        fields = [
            'id', 'transport', 'transport_detail', 'month', 'month_detail',
            'agreed_amount', 'is_active', 'total_paid', 'total_fuel',
            'remaining_amount', 'attendance_count',
            'notes', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'created_at', 'updated_at', 'total_paid', 'total_fuel',
            'remaining_amount', 'attendance_count', 'transport_detail', 'month_detail'
        ]

    def get_transport_detail(self, obj):
        """Transport haqida qo'shimcha ma'lumotlar"""
        return {
            'id': obj.transport.id,
            'name': obj.transport.name,
            'driver_name': obj.transport.driver_name,
            'state_number': obj.transport.state_number,
            'is_active': obj.transport.is_active
        }

    def get_month_detail(self, obj):
        """Oy haqida qo'shimcha ma'lumotlar"""
        month_names = {
            1: "Yanvar", 2: "Fevral", 3: "Mart", 4: "Aprel",
            5: "May", 6: "Iyun", 7: "Iyul", 8: "Avgust",
            9: "Sentyabr", 10: "Oktyabr", 11: "Noyabr", 12: "Dekabr"
        }
        return {
            'id': obj.month.id,
            'year': obj.month.year,
            'month': obj.month.month,
            'month_name': month_names.get(obj.month.month),
            'is_closed': obj.month.is_closed
        }

    def to_representation(self, instance):
        """Qaytariladigan ma'lumotlarga qo'shimcha maydonlar qo'shish"""
        data = super().to_representation(instance)
        data['remaining_amount'] = instance.agreed_amount - instance.total_paid
        data['attendance_count'] = instance.transportattendance_set.filter(is_present=True).count()
        return data

    def validate(self, data):
        """Transport va oy juftligi noyob bo'lishi kerak"""
        transport = data.get('transport')
        month = data.get('month')

        # Yaratilayotganda tekshirish
        if self.instance is None:
            if TransportMonthly.objects.filter(transport=transport, month=month).exists():
                raise serializers.ValidationError(
                    f"Bu transport ({transport}) uchun ({month}) oy allaqachon mavjud"
                )

        # Oy yopilgan bo'lsa, o'zgartirish mumkin emas
        if month.is_closed:
            raise serializers.ValidationError(f"Oy ({month}) yopilgan, o'zgartirish mumkin emas")

        # Kelishilgan summa musbat bo'lishi kerak
        agreed_amount = data.get('agreed_amount')
        if agreed_amount is not None and agreed_amount < 0:
            raise serializers.ValidationError("Kelishilgan summa musbat bo'lishi kerak")

        return data


class TransportAttendanceSerializer(serializers.ModelSerializer):
    """Transport kunlik davomati uchun serializer"""
    transport_detail = serializers.SerializerMethodField()
    date_str = serializers.CharField(write_only=True, required=False)

    class Meta:
        model = TransportAttendance
        fields = [
            'id', 'transport_monthly', 'transport_detail', 'date', 'date_str',
            'is_present', 'fuel_amount', 'notes', 'checked_by',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at', 'transport_detail']

    def get_transport_detail(self, obj):
        """Transport haqida qo'shimcha ma'lumotlar"""
        return {
            'id': obj.transport_monthly.transport.id,
            'name': obj.transport_monthly.transport.name,
            'driver_name': obj.transport_monthly.transport.driver_name,
            'state_number': obj.transport_monthly.transport.state_number
        }

    def validate(self, data):
        """Sana va transport_monthly validatsiyasi"""
        transport_monthly = data.get('transport_monthly')




        # Benzin summasi musbat bo'lishi kerak
        fuel_amount = data.get('fuel_amount')
        if fuel_amount is not None and fuel_amount < 0:
            raise serializers.ValidationError("Benzin summasi musbat bo'lishi kerak")



        return data


class TransportPaymentSerializer(serializers.ModelSerializer):
    """Transport to'lovlari uchun serializer"""
    transport_detail = serializers.SerializerMethodField()
    payment_date_str = serializers.CharField(write_only=True, required=False)
    payment_type_display = serializers.SerializerMethodField()

    class Meta:
        model = TransportPayment
        fields = [
            'id', 'transport_monthly', 'transport_detail', 'amount',
            'payment_type', 'payment_type_display', 'payment_date', 'payment_date_str',
            'notes', 'paid_by', 'created_at', 'updated_at'
        ]
        read_only_fields = ['created_at', 'updated_at', 'transport_detail', 'payment_type_display']

    def get_transport_detail(self, obj):
        """Transport haqida qo'shimcha ma'lumotlar"""
        return {
            'id': obj.transport_monthly.transport.id,
            'name': obj.transport_monthly.transport.name,
            'driver_name': obj.transport_monthly.transport.driver_name,
            'state_number': obj.transport_monthly.transport.state_number
        }

    def get_payment_type_display(self, obj):
        """To'lov turi nomini qaytarish"""
        payment_types = {
            'ADVANCE': 'Avans',
            'SALARY': 'Ish haqi',
            'OTHER': 'Boshqa'
        }
        return payment_types.get(obj.payment_type)

    def validate(self, data):
        """To'lov summasi va transport_monthly validatsiyasi"""
        transport_monthly = data.get('transport_monthly')
        amount = data.get('amount')
        payment_date = data.get('payment_date')
        payment_date_str = data.get('payment_date_str')

        # payment_date_str berilgan bo'lsa payment_date ni o'zgartirish
        if payment_date_str:
            try:
                payment_date = datetime.strptime(payment_date_str, '%Y-%m-%d').date()
                data['payment_date'] = payment_date
            except ValueError:
                raise serializers.ValidationError("Sana formati noto'g'ri (YYYY-MM-DD)")

        # payment_date yo'q bo'lsa xato
        if not payment_date:
            raise serializers.ValidationError("To'lov sanasi ko'rsatilishi shart")

        # Oy yopilgan bo'lsa, o'zgartirish mumkin emas
        if transport_monthly.month.is_closed:
            raise serializers.ValidationError(f"Oy yopilgan, o'zgartirish mumkin emas")

        # To'lov summasi musbat bo'lishi kerak
        if amount <= 0:
            raise serializers.ValidationError("To'lov summasi musbat bo'lishi kerak")

        return data


