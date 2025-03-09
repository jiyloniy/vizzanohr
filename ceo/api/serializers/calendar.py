from rest_framework import serializers
from ceo.models import Calendar
class CalendarSerializer(serializers.ModelSerializer):
    class Meta:
        model = Calendar
        fields = '__all__'