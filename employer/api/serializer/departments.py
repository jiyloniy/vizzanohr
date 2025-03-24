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
        fields = ['id', 'name']


class DepartmentSerializer2(serializers.ModelSerializer):
    groups = serializers.SerializerMethodField()

    def get_groups(self, obj: Departament):
        return GroupSerializer(obj.group_set.all(), many=True).data

    class Meta:
        model = Departament
        fields = ['id', 'name', 'groups']
