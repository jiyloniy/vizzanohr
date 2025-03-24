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

class GroupSerializer2(serializers.ModelSerializer):
    class Meta:
        model = Group
        fields = ['id','name']

class DepartmentSerializer2(serializers.ModelSerializer):
    groups = GroupSerializer(many=True, read_only=True)

    class Meta:
        model = Departament
        fields = ['id','name','groups']
