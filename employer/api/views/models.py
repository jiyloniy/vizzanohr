from django.db.models import Sum, Q, FloatField, F
from django.db.models.functions import Coalesce, Cast
from rest_framework.exceptions import ValidationError

from employer.api.response import ApiResponse
from employer.api.serializer import EmployeerSer
from employer.api.serializer.order import OrderModelSerializer
from employer.api.validator.ish import DailyWorkUpdateValidator, DailyWorkCreateValidator
from employer.api.views.views import BaseEmployeeView
from employer.models.mdoels2 import OrderModels, Tarifications, DailyWork, Orders, OrderSubModels, \
    TarificationCategories
from employer.models.models import Employees
from employer.models.salary import Salary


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
                    ).select_related(
                        'employee',
                        'tarification',
                        'tarification__tarification_category',
                        'tarification__user'
                    )

                    # Barcha ishlagan ishchilar
                    all_workers = all_completed_works.values_list('employee_id', flat=True).distinct()
                    total_quantity2 = 0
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
                        )

                        # Employee_works dictionary ga yig'ish
                        for work in other_works:
                            emp_id = work.employee_id
                            if emp_id not in employee_works:
                                employee_works[emp_id] = {
                                    'employee_id': emp_id,
                                    'employee_name': work.employee.name,
                                    'quantity': 0,
                                    'completed_works': []
                                }

                            employee_works[emp_id]['quantity'] += work.quantity
                            employee_works[emp_id]['completed_works'].append({
                                'date': work.date,
                                'quantity': work.quantity,
                                'from_tarification': {
                                    'id': work.tarification.id,
                                    'name': work.tarification.name,
                                    'category': work.tarification.tarification_category.name,
                                    'assigned_to': EmployeerSer(work.tarification.user).data
                                }
                            })

                        # Task data
                        task_data = {
                            'tarif_id': tarif.id,
                            'name': tarif.name,
                            'category': tarif.tarification_category.name,
                            'assigned_to': EmployeerSer(tarif.user).data,
                            'price': float(tarif.summa),
                            'total_price': float(tarif.summa) * float(total_size_quantity),
                            'own_work': {
                                'quantity': float(own_works['total_quantity']),
                                'completed_works': [
                                    {
                                        'date': work.date,
                                        'quantity': work.quantity,
                                        'from_tarification': {
                                            'id': work.tarification.id,
                                            'name': work.tarification.name,
                                            'category': work.tarification.tarification_category.name,
                                            'assigned_to': EmployeerSer(work.tarification.user).data
                                        }
                                    } for work in all_completed_works.filter(
                                        tarification=tarif,
                                        employee=tarif.user,
                                        is_own_task=True
                                    )
                                ]
                            },
                            'other_works': list(employee_works.values())
                        }

                        # Umumiy bajarilgan ishlar summasi
                        total_quantity = (
                                float(own_works['total_quantity']) +
                                sum(work['quantity'] for work in employee_works.values())
                        )
                        total_earned += total_quantity * float(tarif.summa)
                        total_quantity2 += total_quantity

                        base_data['tasks'].append(task_data)

                    base_data['total_earned'] = float(total_earned)
                    base_data['done_quantity'] = total_quantity2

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

    def post(self, request):
        try:
            # request.data ni list formatiga o'tkazish
            data = request.data if isinstance(request.data, list) else [request.data]

            # Validatsiya
            validator = DailyWorkCreateValidator(data, request.branch_id)
            validator.validate()

            daily_works = []
            for item in data:  # request.data o'rniga data ishlatamiz
                if not isinstance(item, dict):
                    raise ValidationError({
                        'detail': "Noto'g'ri ma'lumot formati",
                        'data': item
                    })

                # DailyWork yaratish
                daily_work = DailyWork.objects.create(
                    employee_id=item.get('employee'),
                    tarification_id=item.get('tarification'),
                    is_own_task=item.get('is_own_task', True),
                    quantity=item.get('quantity'),
                    date=item.get('date')
                )
                daily_works.append(daily_work)

                # Salary ni olish yoki yaratish
                employee = daily_work.employee
                if employee.payment_type == 'piece_work':
                    # O'sha kundagi barcha ishlarni qayta hisoblash
                    total_amount = DailyWork.objects.filter(
                        employee=employee,
                        date=daily_work.date
                    ).annotate(
                        work_amount=F('quantity') * F('tarification__summa')
                    ).aggregate(
                        total=Coalesce(Sum('work_amount'), 0,
                                       output_field=FloatField())
                    )['total']

                    salary, _ = Salary.objects.update_or_create(
                        employee=employee,
                        date=daily_work.date,
                        defaults={'amount': total_amount}
                    )

            return ApiResponse.success(data="Ma'lumotlar saqlandi")

        except ValidationError as e:
            return ApiResponse.error(e.detail)
        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, pk):
        try:
            daily_work = DailyWork.objects.get(pk=pk)

            # Validatsiya
            validator = DailyWorkUpdateValidator(daily_work, request.data)
            validator.validate()

            # Eski summani saqlash
            old_amount = daily_work.quantity * daily_work.tarification.summa

            # DailyWork ni yangilash
            daily_work.quantity = request.data['quantity']
            daily_work.save()

            # Salary ni yangilash
            employee = daily_work.employee
            if employee.payment_type == 'piece_work':
                # O'sha kundagi barcha bajarilgan ishlar summasini hisoblash
                daily_works_sum = DailyWork.objects.filter(
                    employee=employee,
                    date=daily_work.date
                ).exclude(
                    id=daily_work.id  # Yangilangan ishni hisobga olmaymiz
                ).aggregate(
                    total=Coalesce(
                        Sum(F('quantity') * F('tarification__summa')),
                        0.0,
                        output_field=FloatField()
                    )
                )['total']

                # Yangi ish summasini qo'shish
                new_amount = daily_work.quantity * daily_work.tarification.summa
                total_amount = float(daily_works_sum) + new_amount

                # Salary ni yangilash yoki yaratish
                salary, created = Salary.objects.update_or_create(
                    employee=employee,
                    date=daily_work.date,
                    defaults={
                        'amount': total_amount
                    }
                )

            return ApiResponse.success(data="Ma'lumotlar yangilandi")

        except DailyWork.DoesNotExist:
            return ApiResponse.error("Ma'lumot topilmadi", status=404)
        except ValidationError as e:
            return ApiResponse.error(e.detail)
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
