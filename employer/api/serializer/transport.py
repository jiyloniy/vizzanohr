from rest_framework import serializers

from employer.models.Transport import Transport, TransportAttendance, TransportSalary


class TransportSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source='branch.name', read_only=True)

    class Meta:
        model = Transport
        fields = ['id', 'name', 'phone', 'address', 'branch', 'branch_name',
                  'code','model',
                  'salary', 'is_active', 'created_at']
        read_only_fields = ['branch_name']

    def validate_salary(self, value):
        if value <= 0:
            raise serializers.ValidationError("Oylik maosh 0 dan katta bo'lishi kerak")
        return value


class TransportAttendanceSerializer(serializers.ModelSerializer):
    transport_name = serializers.CharField(source='transport.name', read_only=True)
    checked_by_name = serializers.CharField(source='checked_by.name', read_only=True)
    transport_salary = serializers.DecimalField(
        source='transport.salary',
        max_digits=10,
        decimal_places=2,
        read_only=True
    )

    class Meta:
        model = TransportAttendance
        fields = ['id', 'transport', 'transport_name', 'checked_by',
                  'checked_by_name', 'is_checked', 'date', 'transport_salary']


class TransportSalarySerializer(serializers.ModelSerializer):
    transport_name = serializers.CharField(source='transport.name', read_only=True)

    class Meta:
        model = TransportSalary
        fields = ['id', 'transport', 'transport_name', 'salary',
                  'is_paid', 'date', 'created_at']
