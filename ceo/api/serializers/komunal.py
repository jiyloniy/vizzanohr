from rest_framework import serializers

from ceo.models import GasConsumption, ElectricityConsumption, WaterConsumption, ProfitTax


# Serializers
class GasConsumptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = GasConsumption
        fields = '__all__'

class ElectricityConsumptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ElectricityConsumption
        fields = '__all__'

class WaterConsumptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = WaterConsumption
        fields = '__all__'

class ProfitTaxSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfitTax
        fields = '__all__'
