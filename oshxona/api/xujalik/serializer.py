from rest_framework import serializers

from employer.models.models import Employees
from oshxona.api.xujalik.models import UtilityType, DailyUtilityConsumption
from oshxona.api.xujalik.response import ApiResponse


class DailyUtilityConsumptionSerializer(serializers.ModelSerializer):
    """
    Serializer for Daily Utility Consumption
    """
    utility_type = serializers.ChoiceField(choices=UtilityType.CHOICES)
    branch_name = serializers.CharField(source='branch.name', read_only=True)
    created_by_username = serializers.SerializerMethodField()
    def get_created_by_username(self, obj):
        user_id = obj.created_by.id
        try:
            employer = Employees.objects.get(user_id=user_id)
            name = employer.name
            return name
        except Employees.DoesNotExist:
            return ApiResponse.error('xatolik employer topilmadi',status=404)

    class Meta:
        model = DailyUtilityConsumption
        fields = [
            'id',
            'branch',
            'branch_name',
            'utility_type',
            'date',
            'consumption',
            'notes',
            'created_at',
            'created_by',
            'created_by_username'
        ]
        read_only_fields = ['created_at', 'created_by_username']

