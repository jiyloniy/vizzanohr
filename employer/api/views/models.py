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

                    # OrderSizes dan jami quantity
                    total_size_quantity = order_model.order_models_sizes.aggregate(
                        total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                    )['total']

                    # OrderModel uchun barcha tarifikatsiyalar
                    tarifications = Tarifications.objects.filter(
                        tarification_category__submodel__order_model=order_model
                    ).select_related('user', 'tarification_category')

                    # Tarifikatsiyalar summasi
                    total_tarif_sum = tarifications.aggregate(
                        total=Coalesce(Cast(Sum('summa'), output_field=FloatField()), 0.0)
                    )['total']

                    # Barcha bajarilgan ishlar
                    all_completed_works = DailyWork.objects.filter(
                        tarification__tarification_category__submodel__order_model=order_model
                    ).select_related(
                        'employee',
                        'tarification',
                        'tarification__tarification_category',
                        'tarification__user'
                    )

                    # Barcha ishchilar (biriktirilgan va bajaruvchilar)
                    all_employees = set(
                        [w.employee_id for w in all_completed_works] +
                        [t.user_id for t in tarifications]
                    )

                    employees_data = {}
                    tasks_list = []
                    total_earned = 0

                    # Tarifikatsiyalar ro'yxati
                    for tarif in tarifications:
                        # Bu tarifikatsiya bo'yicha bajarilgan ishlar miqdori
                        tarif_completed = all_completed_works.filter(
                            tarification=tarif
                        ).aggregate(
                            total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                        )['total']

                        tasks_list.append({
                            'id': tarif.id,
                            'name': tarif.name,
                            'code': tarif.code,
                            'category': tarif.tarification_category.name,
                            'price': float(tarif.summa),
                            'total_price': float(tarif.summa) * float(total_size_quantity),
                            'assigned_to': EmployeerSer(tarif.user).data,
                            'total_quantity': float(total_size_quantity),  # Jami qilinishi kerak bo'lgan
                            'done_quantity': float(tarif_completed),  # Jami qilingan
                            'remaining_quantity': float(total_size_quantity - tarif_completed)  # Qolgan
                        })

                    # Har bir ishchi uchun ma'lumotlar
                    for emp_id in all_employees:
                        try:
                            employee = Employees.objects.get(id=emp_id)
                            employee_total_earned = 0
                            own_works_sum = 0
                            helped_works_sum = 0

                            # O'ziga biriktirilgan ishlar
                            # O'ziga biriktirilgan ishlar
                            assigned_works = []
                            for tarif in tarifications.filter(user=employee):
                                # O'zi bajargan ishlar
                                completed = all_completed_works.filter(
                                    tarification=tarif,
                                    employee=employee,
                                    is_own_task=True
                                )

                                # O'zi bajargan ishlar miqdori
                                my_completed = completed.aggregate(
                                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                                )['total']

                                # Bu tarifikatsiya bo'yicha jami bajarilgan ishlar
                                total_completed = all_completed_works.filter(
                                    tarification=tarif
                                ).aggregate(
                                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                                )['total']

                                # O'z ishlaridan topilgan summa
                                tarif_own_work_sum = completed.aggregate(
                                    total=Coalesce(
                                        Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()),
                                        0.0)
                                )['total']
                                own_works_sum += tarif_own_work_sum

                                assigned_works.append({
                                    'id': tarif.id,
                                    'name': tarif.name,
                                    'tarif': tarif.code,
                                    'category': tarif.tarification_category.name,
                                    'price': float(tarif.summa),
                                    'total_quantity': float(total_size_quantity),
                                    'earned_amount': float(tarif_own_work_sum),
                                    'remaining_quantity': float(total_size_quantity - total_completed),
                                    'total_completed': float(total_completed),
                                    'my_completed': float(my_completed),
                                    'completed_works': [
                                        {
                                            'id': w.id,
                                            'date': w.date,
                                            'quantity': w.quantity,
                                            'earned': float(w.quantity * tarif.summa)
                                        } for w in completed
                                    ],
                                    'done_by_others': [
                                        {
                                            'id': w.id,
                                            'employee': EmployeerSer(w.employee).data,
                                            'date': w.date,
                                            'quantity': w.quantity,
                                            'earned': float(w.quantity * tarif.summa)
                                        } for w in all_completed_works.filter(
                                            tarification=tarif
                                        ).exclude(employee=employee)
                                    ]
                                })

                            # Boshqalarga biriktirilgan ishlarni bajargan
                            helped_works = []
                            for work in all_completed_works.filter(
                                    employee=employee,
                                    is_own_task=False
                            ):
                                work_earned = work.quantity * work.tarification.summa
                                helped_works_sum += work_earned
                                helped_works.append({
                                    'id': work.id,
                                    'date': work.date,
                                    'quantity': work.quantity,
                                    'earned': float(work_earned),
                                    'task': {
                                        'id': work.tarification.id,
                                        'name': work.tarification.name,
                                        'code': work.tarification.code,
                                        'category': work.tarification.tarification_category.name,
                                        'assigned_to': EmployeerSer(work.tarification.user).data,
                                        'price': float(work.tarification.summa)
                                    }
                                })

                            employee_total_earned = own_works_sum + helped_works_sum
                            total_earned += employee_total_earned

                            employees_data[emp_id] = {
                                'employee': EmployeerSer(employee).data,
                                'assigned_works': assigned_works,
                                'helped_works': helped_works,
                                'total_earned': float(employee_total_earned),
                                'own_works_earned': float(own_works_sum),
                                'helped_works_earned': float(helped_works_sum)
                            }

                        except Employees.DoesNotExist:
                            continue

                    # Response data
                    base_data = {
                        'id': order_model.id,
                        'order_name': order_model.order.name,
                        'model_name': order_model.model.name,
                        'material': order_model.material.name,
                        'total_quantity': float(total_size_quantity),
                        'total_tarif_sum': float(total_tarif_sum),
                        'total_money': float(total_size_quantity) * float(total_tarif_sum),
                        'total_earned': float(total_earned),
                        'employees': list(employees_data.values()),
                        'tasks': tasks_list
                    }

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
            for item in data:
                if not isinstance(item, dict):
                    raise ValidationError({
                        'detail': "Noto'g'ri ma'lumot formati",
                        'data': item
                    })

                # Tarifikatsiyani olish va is_own_task ni aniqlash
                try:
                    tarification = Tarifications.objects.get(id=item.get('tarification'))
                    is_own_task = tarification.user_id == item.get('employee')
                except Tarifications.DoesNotExist:
                    raise ValidationError({
                        'detail': "Tarifikatsiya topilmadi",
                        'tarification_id': item.get('tarification')
                    })

                # DailyWork yaratish
                daily_work = DailyWork.objects.create(
                    employee_id=item.get('employee'),
                    tarification_id=item.get('tarification'),
                    is_own_task=is_own_task,  # Tekshirilgan qiymat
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
                        total=Coalesce(Sum('work_amount'), 0, output_field=FloatField())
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
            a = ['tarification', 'date', 'employee', 'quantity']
            missing_fields = [
                field for field in a if not request.data.get(field)
            ]
            if missing_fields:
                raise ValidationError({
                    'detail': "Quyidagi maydonlar to'ldirilishi shart",
                    'missing_fields': missing_fields
                })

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
                branch_id=branch_id,
            ).filter(~Q(status='kicked')).exclude(
                Q(id__in=assigned_employees) | Q(id__in=worked_employees)
            ).all()
            data = EmployeerSer(unassigned_employees, many=True).data
            return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))


class EmployeeOrderModelDetailView(BaseEmployeeView):
    def get(self, request, order_model_id, employee_id):
        try:
            order_model = OrderModels.objects.get(pk=order_model_id)
            employee = Employees.objects.get(pk=employee_id)

            # Model umumiy ma'lumotlari
            total_size_quantity = order_model.order_models_sizes.aggregate(
                total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
            )['total']

            # 1. Ishchiga biriktirilgan ishlar
            my_tasks = []
            my_tasks_tarifications = Tarifications.objects.filter(
                tarification_category__submodel__order_model=order_model,
                user=employee
            ).select_related('tarification_category')

            for tarif in my_tasks_tarifications:
                # Bu tarifikatsiya bo'yicha bajarilgan ishlar
                task_works = DailyWork.objects.filter(
                    tarification=tarif
                ).select_related('employee').order_by('date')

                # Boshqalar bajargan ishlar
                completed_by_others = []
                for other_emp in task_works.exclude(employee=employee).values('employee', 'employee__name').distinct():
                    emp_works = task_works.filter(employee_id=other_emp['employee'])

                    total_quantity = emp_works.aggregate(
                        total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                    )['total']

                    total_earned = emp_works.aggregate(
                        earned=Coalesce(Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()),
                                        0.0)
                    )['earned']

                    completed_by_others.append({
                        'employee': {
                            'id': other_emp['employee'],
                            'name': other_emp['employee__name']
                        },
                        'total_quantity': float(total_quantity),
                        'total_earned': float(total_earned),
                        'works_by_date': [
                            {
                                'id': work.id,
                                'daily_work_id': work.id,
                                'date': work.date,
                                'quantity': work.quantity,
                                'earned': float(work.quantity * work.tarification.summa)
                            } for work in emp_works
                        ]
                    })

                # O'zi bajargan ishlar
                my_completed = task_works.filter(employee=employee, is_own_task=True)

                my_total_quantity = my_completed.aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                )['total']

                my_total_earned = my_completed.aggregate(
                    earned=Coalesce(Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()), 0.0)
                )['earned']

                # Umumiy bajarilgan ishlar
                total_completed = task_works.aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                )['total']

                my_tasks.append({
                    'id': tarif.id,
                    'name': tarif.name,
                    'category': tarif.tarification_category.name,
                    'price': float(tarif.summa),
                    'total_quantity': float(total_size_quantity),
                    'my_works': [
                        {
                            'id': work.id,
                            'daily_work_id': work.id,
                            'date': work.date,
                            'quantity': work.quantity,
                            'earned': float(work.quantity * work.tarification.summa)
                        } for work in my_completed
                    ],
                    'my_total': {
                        'quantity': float(my_total_quantity),
                        'earned': float(my_total_earned)
                    },
                    'completed_by_others': completed_by_others,
                    'remaining_quantity': float(total_size_quantity - total_completed)
                })

            # 2. Boshqalarning ishlarida yordam bergan
            helped_tasks = {}
            helped_works = DailyWork.objects.filter(
                tarification__tarification_category__submodel__order_model=order_model,
                employee=employee,
                is_own_task=False
            ).select_related(
                'tarification',
                'tarification__tarification_category',
                'tarification__user'
            ).order_by('date')

            for work in helped_works:
                task_key = f"{work.tarification.id}"
                if task_key not in helped_tasks:
                    helped_tasks[task_key] = {
                        'task': {
                            'id': work.tarification.id,
                            'name': work.tarification.name,
                            'category': work.tarification.tarification_category.name,
                            'price': float(work.tarification.summa)
                        },
                        'owner': {
                            'id': work.tarification.user.id,
                            'name': work.tarification.user.name
                        },
                        'works_by_date': [],
                        'total_quantity': 0,
                        'total_earned': 0
                    }

                helped_tasks[task_key]['works_by_date'].append({
                    'id': work.id,
                    'daily_work_id': work.id,
                    'date': work.date,
                    'quantity': work.quantity,
                    'earned': float(work.quantity * work.tarification.summa)
                })
                helped_tasks[task_key]['total_quantity'] += work.quantity
                helped_tasks[task_key]['total_earned'] += float(work.quantity * work.tarification.summa)

            # 3. Kunlik ishlar
            all_dates = DailyWork.objects.filter(
                tarification__tarification_category__submodel__order_model=order_model,
                employee=employee
            ).values_list('date', flat=True).distinct().order_by('date')

            daily_works = []
            total_summary = {
                'own_works_quantity': 0,
                'own_works_earned': 0,
                'helped_works_quantity': 0,
                'helped_works_earned': 0
            }

            for work_date in all_dates:
                date_works = DailyWork.objects.filter(
                    tarification__tarification_category__submodel__order_model=order_model,
                    employee=employee,
                    date=work_date
                ).select_related(
                    'tarification',
                    'tarification__tarification_category',
                    'tarification__user'
                )

                own_works = []
                helped_works = []

                for work in date_works:
                    work_data = {
                        'id': work.id,
                        'daily_work_id': work.id,
                        'task': {
                            'id': work.tarification.id,
                            'name': work.tarification.name,
                            'category': work.tarification.tarification_category.name,
                            'price': float(work.tarification.summa)
                        },
                        'quantity': work.quantity,
                        'earned': float(work.quantity * work.tarification.summa)
                    }

                    if work.is_own_task:
                        own_works.append(work_data)
                        total_summary['own_works_quantity'] += work.quantity
                        total_summary['own_works_earned'] += float(work.quantity * work.tarification.summa)
                    else:
                        work_data['owner'] = {
                            'id': work.tarification.user.id,
                            'name': work.tarification.user.name
                        }
                        helped_works.append(work_data)
                        total_summary['helped_works_quantity'] += work.quantity
                        total_summary['helped_works_earned'] += float(work.quantity * work.tarification.summa)

                daily_works.append({
                    'date': work_date,
                    'own_works': own_works,
                    'helped_works': helped_works,
                    'total_quantity': sum(w.quantity for w in date_works),
                    'total_earned': float(sum(w.quantity * w.tarification.summa for w in date_works))
                })

            response_data = {
                'model': {
                    'id': order_model.id,
                    'order_name': order_model.order.name,
                    'model_name': order_model.model.name,
                    'total_quantity': float(total_size_quantity)
                },
                'employee': {
                    'id': employee.id,
                    'name': employee.name,
                    'department': employee.department.name if employee.department else None,
                    'group': employee.group.name if employee.group else None,
                    'img': getattr(employee.img, 'url', None) if employee.img else None
                },
                'my_tasks': my_tasks,
                'helped_in_tasks': list(helped_tasks.values()),
                'daily_works': daily_works,
                'total_summary': total_summary
            }

            return ApiResponse.success(data=response_data)

        except OrderModels.DoesNotExist:
            return ApiResponse.error({'error': 'OrderModel topilmadi'}, status=404)
        except Employees.DoesNotExist:
            return ApiResponse.error({'error': 'Ishchi topilmadi'}, status=404)
        except Exception as e:
            return ApiResponse.error(str(e))
