from rest_framework import serializers

from ceo.models import AttendanceBonus, EmployeeBonusCalculation


class AttendanceBonusSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttendanceBonus
        fields = '__all__'


class EmployeeBonusCalculationSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmployeeBonusCalculation
        fields = '__all__'

