from datetime import datetime

from django.db.models import (
    Sum, F, ExpressionWrapper,
    FloatField, IntegerField
)
from django.db.models.functions import Coalesce
from rest_framework import serializers

from employer.api.response import ApiResponse
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import Orders, DailyWork, Tarifications


class OrderModelSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    completed_quantity = serializers.IntegerField()
    progress_percentage = serializers.FloatField()


class OrderListSerializer(serializers.ModelSerializer):
    completed_quantity = serializers.IntegerField()
    total_workers = serializers.IntegerField()
    progress_percentage = serializers.FloatField()
    remaining_days = serializers.IntegerField()
    total_amount = serializers.FloatField()
    is_delayed = serializers.BooleanField()
    branch_name = serializers.CharField(source='branch.name')
    status_display = serializers.SerializerMethodField()
    models = OrderModelSerializer(many=True)  # Model ma'lumotlari uchun

    class Meta:
        model = Orders
        fields = [
            'id', 'name', 'quantity', 'status', 'status_display',
            'start_date', 'end_date', 'branch_name',
            'completed_quantity', 'total_workers',
            'progress_percentage', 'remaining_days',
            'total_amount', 'is_delayed', 'models'  # models qo'shildi
        ]


class OrderListView(BaseEmployeeView):
    def get(self, request):
        try:
            # Filterlar
            status = request.GET.get('status')
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            branch_id = request.branch_id
            search = request.GET.get('search')
            sort = request.GET.get('sort', '-start_date')

            # Asosiy queryset
            orders = Orders.objects.all()

            # Filtrlash
            if branch_id:
                orders = orders.filter(branch_id=branch_id)
            if status:
                orders = orders.filter(status=status)
            if start_date:
                orders = orders.filter(start_date__gte=start_date)
            if end_date:
                orders = orders.filter(end_date__lte=end_date)
            if search:
                orders = orders.filter(name__icontains=search)

            orders_data = []
            for order in orders:

                # Daily worklar
                daily_works = DailyWork.objects.filter(
                    tarification__tarification_category__submodel__order_model__order=order
                )
                quantity = Tarifications.objects.filter(
                    tarification_category__submodel__order_model__order=order
                ).count()

                # Completed quantity
                completed_qty = daily_works.aggregate(
                    total=Coalesce(
                        Sum('quantity', output_field=IntegerField()),
                        0
                    )
                )['total']
                print(completed_qty, "\n", quantity)
                # Total workers
                total_workers = daily_works.values('employee').distinct().count()

                # Total amount
                total_amount = daily_works.aggregate(
                    total=Coalesce(
                        Sum(
                            ExpressionWrapper(
                                F('quantity') * F('tarification__summa'),
                                output_field=FloatField()
                            )
                        ),
                        0.0
                    )
                )['total']

                # Progress percentage
                progress = 0.0
                if order.quantity and quantity > 0:
                    progress = float(completed_qty * 100.0) / (float(order.quantity * float(quantity)))

                # Remaining days
                remaining = (order.end_date.date() - datetime.now().date()).days

                # Is delayed
                is_delayed = False
                if order.end_date < datetime.now() and completed_qty < (order.quantity * quantity):
                    is_delayed = True
                models_names = order.order_models.select_related('model').values_list('model__name', flat=True)

                order_data = {
                    'id': order.id,
                    'name': order.name,
                    'quantity': order.quantity,
                    'total_work': quantity,
                    'total_quantity': order.quantity * quantity,
                    'status': order.status,
                    'start_date': order.start_date if order.start_date else None,
                    'end_date': order.end_date if order.end_date else None,
                    'branch_name': order.branch.name if order.branch else None,
                    'completed_quantity': int(completed_qty),
                    'total_workers': int(total_workers),
                    'progress_percentage': float(progress),
                    'remaining_days': int(remaining),
                    'total_amount': float(total_amount),
                    'is_delayed': bool(is_delayed),
                    'models': list(models_names)
                }
                orders_data.append(order_data)

            # Summary statistics
            total_orders = len(orders_data)
            in_progress = sum(1 for o in orders_data if o['status'] == 'in_progress')
            completed = sum(1 for o in orders_data if o['status'] == 'completed')
            delayed = sum(1 for o in orders_data if o['is_delayed'])
            total_workers = sum(o['total_workers'] for o in orders_data)
            total_amount = sum(o['total_amount'] for o in orders_data)

            summary = {
                'total_orders': total_orders,
                'in_progress': in_progress,
                'completed': completed,
                'delayed': delayed,
                'total_workers': total_workers,
                'total_amount': float(total_amount)
            }

            # Sorting
            if sort:
                reverse = False
                if sort.startswith('-'):
                    sort = sort[1:]
                    reverse = True
                orders_data = sorted(
                    orders_data,
                    key=lambda x: x[sort],
                    reverse=reverse
                )

            response = {
                'summary': summary,
                'results': orders_data
            }

            return ApiResponse.success(response)

        except Exception as e:
            return ApiResponse.error(str(e))
