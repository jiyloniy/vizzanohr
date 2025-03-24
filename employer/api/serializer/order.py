from django.db.models import Sum
from rest_framework import serializers

from employer.models.mdoels2 import Orders, OrderModels, OrderSubModels, OrderSizes


class OrderSerializer(serializers.ModelSerializer):
    class Meta:
        model = Orders
        fields = '__all__'


class OrderModelSerializer(serializers.ModelSerializer):
    order_name = serializers.CharField(source='order.name', read_only=True)
    start_date = serializers.DateTimeField(source='order.start_date', read_only=True)
    end_date = serializers.DateTimeField(source='order.end_date', read_only=True)
    model_name = serializers.CharField(source='model.name', read_only=True)
    quantity = serializers.IntegerField(source='order.quantity', read_only=True)
    sizes = serializers.SerializerMethodField()

    def get_sizes(self, obj):
        sizes = OrderSizes.objects.filter(order_model=obj).all()
        data_list = []
        for size in sizes:
            data = {
                'size': size.size.name,
                'quantity': size.quantity,
            }
            data_list.append(data)
        return data_list

    class Meta:
        model = OrderModels
        fields = [
            'id', 'order_name', 'start_date', 'end_date', 'model_name', 'sizes', 'quantity'
        ]


class OrderModelSerializer2(serializers.ModelSerializer):
    order_name = serializers.CharField(source='order.name', read_only=True)
    tatal_quantity = serializers.SerializerMethodField()

    def get_tatal_quantity(self, obj):
        data = OrderSizes.objects.filter(order_model=obj).aggregate(Sum('quantity'))['quantity__sum'] or 0
        return data

    class Meta:
        model = OrderModels
        fields = [
            'id', 'order_name', 'tatal_quantity', '', ''
        ]


class OrderSubModelSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderSubModels
        fields = '__all__'
