from django.db.models import Sum, Q, FloatField
from django.db.models.functions import Coalesce, Cast

from employer.api.response import ApiResponse
from employer.api.serializer import EmployeerSer
from employer.api.serializer.order import OrderModelSerializer
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import OrderModels, Tarifications, DailyWork, Orders, OrderSubModels, \
    TarificationCategories
from employer.models.models import Employees


class OrderModelView(BaseEmployeeView):
    def get(self, request, pk=None):
        try:
            branch_id = request.branch_id

            if pk:
                try:
                    # OrderModel ma'lumotlarini olish
                    order_model = OrderModels.objects.get(pk=pk)

                    # OrderSizes dan jami quantity olish
                    total_size_quantity = order_model.order_models_sizes.aggregate(
                        total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                    )['total']

                    # OrderModel uchun barcha tarifikatsiyalarni olish
                    tarifications = Tarifications.objects.filter(
                        tarification_category__submodel__order_model=order_model
                    ).select_related('user', 'tarification_category')

                    # Tarifikatsiyalar summasi
                    total_tarif_sum = tarifications.aggregate(
                        total=Coalesce(Cast(Sum('summa'), output_field=FloatField()), 0.0)
                    )['total']

                    # Asosiy ma'lumotlar
                    base_data = {
                        'id': order_model.id,
                        'order_name': order_model.order.name,
                        'model_name': order_model.model.name,
                        'material': order_model.material.name,
                        'total_quantity': float(total_size_quantity),
                        'total_tarif_sum': float(total_tarif_sum),
                        'total_money': float(total_size_quantity) * float(total_tarif_sum),
                        'tasks': []
                    }

                    # Barcha bajarilgan ishlarni olish
                    all_completed_works = DailyWork.objects.filter(
                        tarification__tarification_category__submodel__order_model=order_model
                    ).select_related('employee', 'tarification')

                    # Barcha ishlagan ishchilar
                    all_workers = all_completed_works.values_list('employee_id', flat=True).distinct()

                    total_earned = 0
                    for tarif in tarifications:
                        # Tarifikatsiya egasining ishlari
                        own_works = all_completed_works.filter(
                            tarification=tarif,
                            employee=tarif.user,
                            is_own_task=True
                        ).aggregate(
                            total_quantity=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                        )

                        # Boshqalar bajargan ishlar
                        employee_works = {}

                        # Barcha ishlagan ishchilarning ishlari
                        other_works = all_completed_works.filter(
                            tarification=tarif,
                            employee_id__in=all_workers
                        ).exclude(
                            Q(employee=tarif.user, is_own_task=True)
                        ).values(
                            'employee__id',
                            'employee__name'
                        ).annotate(
                            total_quantity=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                        )

                        # Employee_works dictionary ga yig'ish
                        for work in other_works:
                            emp_id = work['employee__id']
                            if emp_id not in employee_works:
                                employee_works[emp_id] = {
                                    'employee_id': emp_id,
                                    'employee_name': work['employee__name'],
                                    'quantity': 0
                                }
                            employee_works[emp_id]['quantity'] += float(work['total_quantity'])

                        # Tarifikatsiya uchun summa
                        task_price = float(tarif.summa) * float(total_size_quantity)

                        task_data = {
                            'tarif_id': tarif.id,
                            'name': tarif.name,
                            'category': tarif.tarification_category.name,
                            'assigned_to': EmployeerSer(tarif.user).data,
                            'price': float(tarif.summa),  # Bitta dona uchun narx
                            'total_price': task_price,  # Jami narx (summa * quantity)
                            'own_work': {
                                'quantity': float(own_works['total_quantity'])
                            },
                            'other_works': list(employee_works.values())
                        }

                        # Umumiy bajarilgan ishlar summasi
                        total_quantity = (
                                float(own_works['total_quantity']) +
                                sum(work['quantity'] for work in employee_works.values())
                        )
                        total_earned += total_quantity * float(tarif.summa)

                        base_data['tasks'].append(task_data)

                    base_data['total_earned'] = float(total_earned)

                    return ApiResponse.success(data=base_data)

                except OrderModels.DoesNotExist:
                    return ApiResponse.error({'error': 'OrderModel topilmadi'}, status=404)

            else:
                # Barcha order modellar ro'yxati
                orders = Orders.objects.filter(branch_id=branch_id)
                order_models = OrderModels.objects.filter(
                    order__in=orders
                ).select_related('order', 'model', 'material')

                data = OrderModelSerializer(order_models, many=True).data
                return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))


class UnassignedEmployeesView(BaseEmployeeView):
    def get(self, request, order_model_id):
        try:
            branch_id = request.branch_id

            # OrderModel dan submodellarni olish
            order_submodels = OrderSubModels.objects.filter(
                order_model_id=order_model_id
            )

            # Submodellardan tarifikatsiya kategoriyalarini olish
            tarif_categories = TarificationCategories.objects.filter(
                submodel__in=order_submodels
            )

            # Kategoriyalardan tarifikatsiyalarni olish
            assigned_employees = Tarifications.objects.filter(
                tarification_category_id__in=tarif_categories
            ).values_list('user_id', flat=True).distinct()

            # Shu ordermodel bo'yicha ishlagan ishchilarni olish
            worked_employees = DailyWork.objects.filter(
                tarification__tarification_category__in=tarif_categories
            ).values_list('employee_id', flat=True).distinct()

            # Branch dagi barcha ishchilardan:
            # - tarifikatsiyada qatnashmaganlarini VA
            # - shu ordermodel bo'yicha ishlamaganlarni olish
            unassigned_employees = Employees.objects.filter(
                branch_id=branch_id
            ).exclude(
                Q(id__in=assigned_employees) | Q(id__in=worked_employees)
            ).values('id', 'name')
            data = EmployeerSer(unassigned_employees, many=True).data
            return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))
