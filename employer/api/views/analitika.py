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
            # Filterlar - default qiymatlar bilan
            status = request.GET.get('status', '')
            start_date = request.GET.get('start_date', '')
            end_date = request.GET.get('end_date', '')
            branch_id = request.branch_id
            search = request.GET.get('search', '').strip()
            sort = request.GET.get('sort', '-start_date')

            try:
                # Asosiy queryset
                orders = Orders.objects.select_related('branch').prefetch_related(
                    'order_models',
                    'order_models__model'
                )

                # Filtrlash
                if branch_id:
                    orders = orders.filter(branch_id=branch_id)
                if status:
                    orders = orders.filter(status=status)
                if start_date:
                    try:
                        orders = orders.filter(start_date__gte=start_date)
                    except ValueError:
                        pass
                if end_date:
                    try:
                        orders = orders.filter(end_date__lte=end_date)
                    except ValueError:
                        pass
                if search:
                    orders = orders.filter(name__icontains=search)

                orders_data = []
                for order in orders:
                    try:
                        # Daily worklar
                        daily_works = DailyWork.objects.filter(
                            tarification__tarification_category__submodel__order_model__order=order
                        )

                        # Tarifikatsiyalar soni
                        quantity = Tarifications.objects.filter(
                            tarification_category__submodel__order_model__order=order
                        ).count()

                        # Completed quantity - None bo'lsa 0
                        completed_qty = daily_works.aggregate(
                            total=Coalesce(
                                Sum('quantity', output_field=IntegerField()),
                                Value(0)
                            )
                        ).get('total', 0) or 0

                        # Total workers - None bo'lsa 0
                        total_workers = daily_works.values('employee').distinct().count() or 0

                        # Total amount - None bo'lsa 0.0
                        total_amount = daily_works.aggregate(
                            total=Coalesce(
                                Sum(
                                    ExpressionWrapper(
                                        F('quantity') * F('tarification__summa'),
                                        output_field=FloatField()
                                    )
                                ),
                                Value(0.0)
                            )
                        ).get('total', 0.0) or 0.0

                        # Progress percentage - xavfsiz hisoblash
                        progress = 0.0
                        try:
                            if order.quantity and quantity > 0:
                                progress = float(completed_qty * 100.0) / float(order.quantity * quantity)
                                progress = min(100.0, max(0.0, progress))  # 0-100 oralig'ida
                        except (TypeError, ZeroDivisionError):
                            progress = 0.0

                        # Remaining days - xavfsiz hisoblash
                        remaining = 0
                        try:
                            if order.end_date:
                                remaining = (order.end_date.date() - datetime.now().date()).days
                        except (AttributeError, TypeError):
                            remaining = 0

                        # Is delayed - xavfsiz hisoblash
                        is_delayed = False
                        try:
                            if order.end_date and remaining < 0:
                                is_delayed = True
                        except (AttributeError, TypeError):
                            is_delayed = False

                        # Model nomlari - None bo'lsa bo'sh ro'yxat
                        models_names = list(order.order_models.select_related('model')
                                            .values_list('model__name', flat=True))
                        models_names = [name for name in models_names if name]  # None larni filtrlash

                        order_data = {
                            'id': order.id,
                            'name': order.name or '',
                            'quantity': order.quantity or 0,
                            'total_work': quantity,
                            'total_quantity': (order.quantity or 0) * quantity,
                            'status': order.status or '',
                            'start_date': order.start_date if order.start_date else None,
                            'end_date': order.end_date if order.end_date else None,
                            'branch_name': order.branch.name if order.branch else None,
                            'completed_quantity': int(completed_qty),
                            'total_workers': int(total_workers),
                            'progress_percentage': float(progress),
                            'remaining_days': int(remaining),
                            'total_amount': float(total_amount),
                            'is_delayed': bool(is_delayed),
                            'models': models_names
                        }
                        orders_data.append(order_data)
                    except Exception as order_error:
                        continue  # Skip failed orders but continue processing others

                # Summary statistics - xavfsiz hisoblash
                total_orders = len(orders_data)
                in_progress = sum(1 for o in orders_data if o.get('status') == 'in_progress')
                completed = sum(1 for o in orders_data if o.get('status') == 'completed')
                delayed = sum(1 for o in orders_data if o.get('is_delayed'))
                total_workers = sum(o.get('total_workers', 0) for o in orders_data)
                total_amount = sum(o.get('total_amount', 0.0) for o in orders_data)

                summary = {
                    'total_orders': total_orders,
                    'in_progress': in_progress,
                    'completed': completed,
                    'delayed': delayed,
                    'total_workers': total_workers,
                    'total_amount': float(total_amount)
                }

                # Sorting - xavfsiz sorting
                if sort:
                    reverse = False
                    if sort.startswith('-'):
                        sort = sort[1:]
                        reverse = True

                    # Sort key function that safely handles missing or None values
                    def safe_sort_key(x):
                        value = x.get(sort)
                        if value is None:
                            return -float('inf') if reverse else float('inf')
                        return value

                    try:
                        orders_data = sorted(
                            orders_data,
                            key=safe_sort_key,
                            reverse=reverse
                        )
                    except Exception as sort_error:
                        pass  # Keep original order if sorting fails

                response = {
                    'summary': summary,
                    'results': orders_data
                }

                return ApiResponse.success(response)

            except Exception as query_error:
                return ApiResponse.error(f"Ma'lumotlarni olishda xatolik: {str(query_error)}", status=400)

        except Exception as e:
            return ApiResponse.error(str(e), status=400)
