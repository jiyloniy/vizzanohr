from rest_framework import serializers


# Serializers
class TrendSerializer(serializers.Serializer):
    period = serializers.DateTimeField()
    total = serializers.IntegerField()
    present = serializers.IntegerField()
    absent = serializers.IntegerField()
    late = serializers.IntegerField()
    efficiency = serializers.FloatField()


class HourlyTrendSerializer(serializers.Serializer):
    hour = serializers.DateTimeField()
    total = serializers.IntegerField()
    present = serializers.IntegerField()
    late = serializers.IntegerField()

