from rest_framework.serializers import ModelSerializer
from .models import Role, Lid


class RoleSerializer(ModelSerializer):
    class Meta:
        model = Role
        fields = '__all__'


class LidSerializer(ModelSerializer):
    class Meta:
        model = Lid
        fields = '__all__'

