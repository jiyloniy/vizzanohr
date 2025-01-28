from rest_framework import serializers

from employer.models.models import Departament, Group


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Departament
        fields = '__all__'


class GroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = Group
        fields = '__all__'
