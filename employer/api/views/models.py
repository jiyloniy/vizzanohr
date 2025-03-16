from django.db import transaction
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
            branch_id = request.branch_id or None

            if pk:
                try:
                    # OrderModel ma'lumotlarini olish
                    order_model = OrderModels.objects.get(pk=pk)

                    # OrderSizes dan jami quantity - order topilmasa 0
                    total_size_quantity = order_model.order.quantity if order_model.order else 0

                    # OrderModel uchun barcha tarifikatsiyalar
                    tarifications = Tarifications.objects.filter(
                        tarification_category__submodel__order_model=order_model
                    ).all()

                    # Tarifikatsiyalar summasi - None bo'lsa 0
                    total_tarif_sum = tarifications.aggregate(
                        total=Coalesce(Cast(Sum('summa'), output_field=FloatField()), 0.0)
                    ).get('total', 0.0) or 0.0

                    # Barcha bajarilgan ishlar
                    all_completed_works = DailyWork.objects.filter(
                        tarification__tarification_category__submodel__order_model=order_model
                    ).all()

                    # Barcha ishchilar (biriktirilgan va bajaruvchilar)
                    # Null qiymatlarni tekshirish
                    employee_ids_from_works = [w.employee_id for w in all_completed_works if w.employee_id is not None]
                    employee_ids_from_tarifs = []

                    # Tarification.user null bo'lmaganligini tekshirish
                    for t in tarifications:
                        try:
                            if t.user_id is not None:
                                employee_ids_from_tarifs.append(t.user_id)
                        except:
                            # Agar user attributi mavjud bo'lmasa yoki boshqa xato bo'lsa, o'tkazib yuboramiz
                            pass

                    all_employees = set(employee_ids_from_works + employee_ids_from_tarifs)

                    employees_data = {}
                    tasks_list = []
                    total_earned = 0

                    # Tarifikatsiyalar ro'yxati
                    for tarif in tarifications:
                        if not tarif:
                            continue

                        # Bu tarifikatsiya bo'yicha bajarilgan ishlar miqdori
                        tarif_completed = all_completed_works.filter(
                            tarification=tarif
                        ).aggregate(
                            total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                        ).get('total', 0.0) or 0.0

                        # User null bo'lmaganligini tekshiramiz
                        assigned_to_data = None
                        try:
                            if tarif.user is not None:
                                assigned_to_data = EmployeerSer(tarif.user).data
                        except:
                            # User mavjud bo'lmasa yoki null bo'lsa, None qiymatini ishlatamiz
                            pass

                        tasks_list.append({
                            'id': tarif.id,
                            'name': tarif.name or "",
                            'code': tarif.code or "",
                            'category': tarif.tarification_category.name if tarif.tarification_category else "",
                            'price': float(tarif.summa or 0),
                            'total_price': float(tarif.summa or 0) * float(total_size_quantity),
                            'assigned_to': assigned_to_data,
                            'total_quantity': float(total_size_quantity),
                            'done_quantity': float(tarif_completed),
                            'remaining_quantity': float(total_size_quantity - tarif_completed)
                        })

                    # Har bir ishchi uchun ma'lumotlar
                    for emp_id in all_employees:
                        if not emp_id:
                            continue

                        try:
                            employee = Employees.objects.get(id=emp_id)
                            own_works_sum = 0
                            helped_works_sum = 0

                            # O'ziga biriktirilgan ishlar
                            assigned_works = []

                            # employee ga tegishli tarifikatsiyalarni olish, null qiymatlarni tekshirish bilan
                            employee_tarifs = []
                            for tarif in tarifications:
                                try:
                                    if tarif.user_id is not None and tarif.user_id == emp_id:
                                        employee_tarifs.append(tarif)
                                except:
                                    # user_id mavjud bo'lmasa yoki boshqa xato bo'lsa, o'tkazib yuboramiz
                                    pass

                            # Biriktirilgan tarifikatsiyalar bo'yicha ma'lumotlar
                            for tarif in employee_tarifs:
                                if not tarif:
                                    continue

                                # O'zi bajargan ishlar
                                completed = all_completed_works.filter(
                                    tarification=tarif,
                                    employee=employee,
                                    is_own_task=True
                                )

                                # O'zi bajargan ishlar miqdori
                                my_completed = completed.aggregate(
                                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                                ).get('total', 0.0) or 0.0

                                # Bu tarifikatsiya bo'yicha jami bajarilgan ishlar
                                total_completed = all_completed_works.filter(
                                    tarification=tarif
                                ).aggregate(
                                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                                ).get('total', 0.0) or 0.0

                                # O'z ishlaridan topilgan summa
                                tarif_own_work_sum = completed.aggregate(
                                    total=Coalesce(
                                        Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()),
                                        0.0)
                                ).get('total', 0.0) or 0.0
                                own_works_sum += tarif_own_work_sum

                                assigned_works.append({
                                    'id': tarif.id,
                                    'name': tarif.name or "",
                                    'tarif': tarif.code or "",
                                    'category': tarif.tarification_category.name if tarif.tarification_category else "",
                                    'price': float(tarif.summa or 0),
                                    'total_quantity': float(total_size_quantity),
                                    'earned_amount': float(tarif_own_work_sum),
                                    'remaining_quantity': float(total_size_quantity - total_completed),
                                    'total_completed': float(total_completed),
                                    'my_completed': float(my_completed),
                                    'completed_works': [
                                        {
                                            'id': w.id,
                                            'date': w.date,
                                            'quantity': w.quantity or 0,
                                            'earned': float((w.quantity or 0) * (tarif.summa or 0))
                                        } for w in completed if w
                                    ],
                                    'done_by_others': [
                                        {
                                            'id': w.id,
                                            'employee': EmployeerSer(w.employee).data if w.employee else None,
                                            'date': w.date,
                                            'quantity': w.quantity or 0,
                                            'earned': float((w.quantity or 0) * (tarif.summa or 0))
                                        } for w in all_completed_works.filter(
                                            tarification=tarif
                                        ).exclude(employee=employee) if w
                                    ]
                                })

                            # Boshqalarga biriktirilgan ishlarni bajargan
                            helped_works = []
                            for work in all_completed_works.filter(
                                    employee=employee,
                                    is_own_task=False
                            ):
                                if not work or not work.tarification:
                                    continue

                                work_earned = (work.quantity or 0) * (work.tarification.summa or 0)
                                helped_works_sum += work_earned

                                # Tarifga belgilangan user null bo'lmaganligini tekshiramiz
                                assigned_to_data = None
                                try:
                                    if work.tarification.user is not None:
                                        assigned_to_data = EmployeerSer(work.tarification.user).data
                                except:
                                    # User mavjud bo'lmasa yoki null bo'lsa, None qiymatini ishlatamiz
                                    pass

                                helped_works.append({
                                    'id': work.id,
                                    'date': work.date,
                                    'quantity': work.quantity or 0,
                                    'earned': float(work_earned),
                                    'task': {
                                        'id': work.tarification.id,
                                        'name': work.tarification.name or "",
                                        'code': work.tarification.code or "",
                                        'category': work.tarification.tarification_category.name if work.tarification.tarification_category else "",
                                        'assigned_to': assigned_to_data,
                                        'price': float(work.tarification.summa or 0)
                                    }
                                })

                            employee_total_earned = own_works_sum + helped_works_sum
                            total_earned += employee_total_earned

                            employees_data[emp_id] = {
                                'employee': EmployeerSer(employee).data if employee else None,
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
                        'order_name': order_model.order.name if order_model.order else "",
                        'model_name': order_model.model.name if order_model.model else "",
                        'material': order_model.material.name if getattr(order_model, 'material', None) else "",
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
                orders = Orders.objects.filter(branch_id=branch_id) if branch_id else Orders.objects.none()
                order_models = OrderModels.objects.filter(
                    order__in=orders
                ).all()

                data = OrderModelSerializer(order_models, many=True).data
                return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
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

    @transaction.atomic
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
            branch_id = request.branch_id or None
            if not order_model_id:
                return ApiResponse.error({'error': 'order_model_id kiritilmagan'}, status=400)

            try:
                # OrderModel mavjudligini tekshirish
                order_model = OrderModels.objects.filter(id=order_model_id).first()
                if not order_model:
                    return ApiResponse.error({'error': 'OrderModel topilmadi'}, status=404)

                # OrderModel dan submodellarni olish
                order_submodels = OrderSubModels.objects.filter(
                    order_model_id=order_model_id
                ).select_related('order_model', 'submodel')

                if not order_submodels.exists():
                    # Agar submodellar bo'lmasa bo'sh natija qaytarish
                    return ApiResponse.success(data=[])

                # Submodellardan tarifikatsiya kategoriyalarini olish
                tarif_categories = TarificationCategories.objects.filter(
                    submodel__in=order_submodels
                ).select_related('submodel')

                # Kategoriyalardan tarifikatsiyalarni olish
                assigned_employees = Tarifications.objects.filter(
                    tarification_category_id__in=tarif_categories.values_list('id', flat=True)
                ).values_list('user_id', flat=True).distinct()

                # None qiymatlarni filtrlash
                assigned_employees = [emp_id for emp_id in assigned_employees if emp_id is not None]

                # Shu ordermodel bo'yicha ishlagan ishchilarni olish
                worked_employees = DailyWork.objects.filter(
                    tarification__tarification_category__in=tarif_categories
                ).values_list('employee_id', flat=True).distinct()

                # None qiymatlarni filtrlash
                worked_employees = [emp_id for emp_id in worked_employees if emp_id is not None]

                # Branch dagi barcha ishchilardan:
                # - tarifikatsiyada qatnashmaganlarini VA
                # - shu ordermodel bo'yicha ishlamaganlarni olish
                unassigned_query = Employees.objects.filter(
                    branch_id=branch_id
                ).select_related('branch', 'department', 'group')

                if assigned_employees:
                    unassigned_query = unassigned_query.exclude(id__in=assigned_employees)

                if worked_employees:
                    unassigned_query = unassigned_query.exclude(id__in=worked_employees)

                # Kicked statusdagi ishchilarni chiqarib tashlash
                unassigned_employees = unassigned_query.filter(
                    ~Q(status='kicked')
                ).distinct()

                # Serializatsiya
                data = EmployeerSer(
                    unassigned_employees if unassigned_employees.exists() else [],
                    many=True
                ).data

                return ApiResponse.success(data=data)

            except OrderModels.DoesNotExist:
                return ApiResponse.error({'error': 'OrderModel topilmadi'}, status=404)

        except Exception as e:
            return ApiResponse.error({
                'error': f'Xatolik yuz berdi: {str(e)}'
            }, status=500)


class EmployeeOrderModelDetailView(BaseEmployeeView):
    def get(self, request, order_model_id, employee_id):
        try:
            # Asosiy obyektlarni olish va tekshirish
            try:
                order_model = OrderModels.objects.select_related(
                    'order'
                ).get(pk=order_model_id)
            except OrderModels.DoesNotExist:
                return ApiResponse.error({'error': 'OrderModel topilmadi'}, status=404)

            try:
                employee = Employees.objects.select_related(
                    'department'
                ).get(pk=employee_id)
            except Employees.DoesNotExist:
                return ApiResponse.error({'error': 'Ishchi topilmadi'}, status=404)

            # Model umumiy ma'lumotlari
            total_size_quantity = order_model.order.quantity if order_model.order and order_model.order.quantity else 0

            # 1. Ishchiga biriktirilgan ishlar
            my_tasks = []

            # Null user qiymatlarini tekshirish uchun select_related bilan birga ishlaymiz
            # try/except bloklari bilan o'raymiz
            try:
                my_tasks_tarifications = Tarifications.objects.filter(
                    tarification_category__submodel__order_model=order_model,
                    user=employee
                ).select_related('tarification_category', 'user')
            except Exception:
                # User field bilan bog'liq xatoliklarni boshqarish
                # Agar user field mavjud bo'lmasa yoki boshqa muammo bo'lsa
                # manual ravishda mos tariflarni topamiz
                my_tasks_tarifications = []
                all_tarifs = Tarifications.objects.filter(
                    tarification_category__submodel__order_model=order_model
                ).select_related('tarification_category')

                for tarif in all_tarifs:
                    try:
                        if tarif.user and tarif.user.id == employee.id:
                            my_tasks_tarifications.append(tarif)
                    except Exception:
                        # Agar user null bo'lsa yoki attribute error bo'lsa, davom etamiz
                        continue

            for tarif in my_tasks_tarifications:
                if not tarif:
                    continue

                # Bu tarifikatsiya bo'yicha bajarilgan ishlar
                task_works = DailyWork.objects.filter(
                    tarification=tarif
                ).select_related('employee', 'tarification').order_by('date')

                # Boshqalar bajargan ishlar
                completed_by_others = []
                other_employees = task_works.exclude(
                    employee=employee
                ).values('employee', 'employee__name').distinct()

                for other_emp in other_employees:
                    if not other_emp.get('employee'):
                        continue

                    emp_works = task_works.filter(employee_id=other_emp['employee'])

                    total_quantity = emp_works.aggregate(
                        total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                    ).get('total', 0.0) or 0.0

                    total_earned = emp_works.aggregate(
                        earned=Coalesce(Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()),
                                        0.0)
                    ).get('earned', 0.0) or 0.0

                    works_by_date = []
                    for work in emp_works:
                        if not work or not work.tarification:
                            continue
                        works_by_date.append({
                            'id': work.id,
                            'daily_work_id': work.id,
                            'date': work.date,
                            'quantity': work.quantity or 0,
                            'earned': float((work.quantity or 0) * (work.tarification.summa or 0))
                        })

                    completed_by_others.append({
                        'employee': {
                            'id': other_emp.get('employee'),
                            'name': other_emp.get('employee__name', '')
                        },
                        'total_quantity': float(total_quantity),
                        'total_earned': float(total_earned),
                        'works_by_date': works_by_date
                    })

                # O'zi bajargan ishlar
                my_completed = task_works.filter(employee=employee, is_own_task=True)

                my_total_quantity = my_completed.aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                ).get('total', 0.0) or 0.0

                my_total_earned = my_completed.aggregate(
                    earned=Coalesce(Cast(Sum(F('quantity') * F('tarification__summa')), output_field=FloatField()), 0.0)
                ).get('earned', 0.0) or 0.0

                # Umumiy bajarilgan ishlar
                total_completed = task_works.aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                ).get('total', 0.0) or 0.0

                my_works = []
                for work in my_completed:
                    if not work or not work.tarification:
                        continue
                    my_works.append({
                        'id': work.id,
                        'daily_work_id': work.id,
                        'date': work.date,
                        'quantity': work.quantity or 0,
                        'earned': float((work.quantity or 0) * (work.tarification.summa or 0))
                    })

                my_tasks.append({
                    'id': tarif.id,
                    'name': tarif.name or '',
                    'code': tarif.code or '',
                    'category': tarif.tarification_category.name if tarif.tarification_category else '',
                    'price': float(tarif.summa or 0),
                    'total_quantity': float(total_size_quantity),
                    'my_works': my_works,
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
                if not work or not work.tarification:
                    continue

                task_key = str(work.tarification.id)
                if task_key not in helped_tasks:
                    # User qiymatlarini tekshiramiz
                    user_id = None
                    user_name = ''
                    try:
                        if work.tarification.user:
                            user_id = work.tarification.user.id
                            user_name = work.tarification.user.name or ''
                    except Exception:
                        # User null bo'lsa yoki attribute error bo'lsa, default qiymatlar
                        pass

                    helped_tasks[task_key] = {
                        'task': {
                            'id': work.tarification.id,
                            'name': work.tarification.name or '',
                            'code': work.tarification.code or '',
                            'category': work.tarification.tarification_category.name if work.tarification.tarification_category else '',
                            'price': float(work.tarification.summa or 0)
                        },
                        'owner': {
                            'id': user_id,
                            'name': user_name
                        },
                        'works_by_date': [],
                        'total_quantity': 0,
                        'total_earned': 0
                    }

                earned = float((work.quantity or 0) * (work.tarification.summa or 0))
                helped_tasks[task_key]['works_by_date'].append({
                    'id': work.id,
                    'daily_work_id': work.id,
                    'date': work.date,
                    'quantity': work.quantity or 0,
                    'earned': earned
                })
                helped_tasks[task_key]['total_quantity'] += (work.quantity or 0)
                helped_tasks[task_key]['total_earned'] += earned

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
                    if not work or not work.tarification:
                        continue

                    work_data = {
                        'id': work.id,
                        'daily_work_id': work.id,
                        'task': {
                            'id': work.tarification.id,
                            'name': work.tarification.name or '',
                            'code': work.tarification.code or '',
                            'category': work.tarification.tarification_category.name if work.tarification.tarification_category else '',
                            'price': float(work.tarification.summa or 0)
                        },
                        'quantity': work.quantity or 0,
                        'earned': float((work.quantity or 0) * (work.tarification.summa or 0))
                    }

                    if work.is_own_task:
                        own_works.append(work_data)
                        total_summary['own_works_quantity'] += (work.quantity or 0)
                        total_summary['own_works_earned'] += float(
                            (work.quantity or 0) * (work.tarification.summa or 0))
                    else:
                        # User qiymatlarini tekshiramiz
                        user_id = None
                        user_name = ''
                        try:
                            if work.tarification.user:
                                user_id = work.tarification.user.id
                                user_name = work.tarification.user.name or ''
                        except Exception:
                            # User null bo'lsa yoki attribute error bo'lsa, default qiymatlar
                            pass

                        work_data['owner'] = {
                            'id': user_id,
                            'name': user_name
                        }
                        helped_works.append(work_data)
                        total_summary['helped_works_quantity'] += (work.quantity or 0)
                        total_summary['helped_works_earned'] += float(
                            (work.quantity or 0) * (work.tarification.summa or 0))

                total_quantity = sum(w.quantity or 0 for w in date_works)
                total_earned = sum(float((w.quantity or 0) * (w.tarification.summa or 0)) for w in date_works)

                daily_works.append({
                    'date': work_date,
                    'own_works': own_works,
                    'helped_works': helped_works,
                    'total_quantity': total_quantity,
                    'total_earned': float(total_earned)
                })

            response_data = {
                'model': {
                    'id': order_model.id,
                    'order_name': order_model.order.name if order_model.order else '',
                    'model_name': order_model.model.name if order_model.model else '',
                    'total_quantity': float(total_size_quantity)
                },
                'employee': {
                    'id': employee.id,
                    'name': employee.name or '',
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

        except Exception as e:
            return ApiResponse.error(str(e))
