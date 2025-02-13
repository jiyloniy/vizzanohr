from datetime import datetime

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.db.models.functions import Coalesce, Cast
from django.forms import FloatField

from employer.models.mdoels2 import Tarifications, DailyWork
from employer.models.models import Attendance, Employees


class DailyWorkCreateValidator:
    def __init__(self, data, branch_id):
        self.data = data if isinstance(data, list) else [data]
        self.branch_id = branch_id
        self.errors = []
        self.today = datetime.now().date()

    def validate(self):
        self._validate_base_data()
        self._validate_employee_status()
        self._validate_employee_attendance()
        self._validate_tarification()
        self._validate_quantity()

        if self.errors:
            raise ValidationError({
                'detail': "Validatsiya xatoliklari mavjud",
                'errors': self.errors
            })
        return True

    def _validate_base_data(self):
        for item in self.data:
            required_fields = ['employee', 'tarification', 'quantity']
            missing_fields = [
                field for field in required_fields
                if not item.get(field)
            ]

            if missing_fields:
                self.errors.append({
                    'detail': "Quyidagi maydonlar to'ldirilishi shart",
                    'missing_fields': missing_fields
                })

    def _validate_employee_status(self):
        """Ishchining holati va turini tekshirish"""
        for item in self.data:
            try:
                employee = Employees.objects.get(
                    id=item.get('employee'),
                    branch_id=self.branch_id
                )

                # Ishdan ketgan
                if employee.status == 'kicked':
                    self.errors.append({
                        'detail': "Ishdan ketgan hodimga ish biriktirib bo'lmaydi",
                        'employee_id': employee.id
                    })
                    continue

                # Rezerv hodim
                # if employee.status == 'reserv':
                #     self.errors.append({
                #         'detail': "Rezerv hodimga ish biriktirib bo'lmaydi",
                #         'employee_id': employee.id
                #     })
                #     continue

                # AUP hodim
                # if employee.type == 'aup':
                #     self.errors.append({
                #         'detail': "AUP hodimga ish biriktirib bo'lmaydi",
                #         'employee_id': employee.id
                #     })
                #     continue

                # Soatbay to'lov
                # if employee.payment_type == 'hourly':
                #     self.errors.append({
                #         'detail': "Soatbay to'lov oluvchi hodimga ish biriktirib bo'lmaydi",
                #         'employee_id': employee.id
                #     })
                #     continue

            except Employees.DoesNotExist:
                self.errors.append({
                    'detail': "Hodim topilmadi",
                    'employee_id': item.get('employee')
                })

    def _validate_employee_attendance(self):
        for item in self.data:
            employee_id = item.get('employee')
            if not employee_id:
                continue

            attendance = Attendance.objects.filter(
                employee_id=employee_id,
                date=self.today
            ).first()

            if not attendance:
                self.errors.append({
                    'detail': "Hodim bugun ishga kelmagan",
                    'employee_id': employee_id
                })
                continue

            if attendance.status == 'ABSENT':
                self.errors.append({
                    'detail': "Hodim bugun ishga kelmagan (ABSENT)",
                    'employee_id': employee_id
                })

    def _validate_tarification(self):
        for item in self.data:
            tarification_id = item.get('tarification')
            employee_id = item.get('employee')

            if not (tarification_id and employee_id):
                continue

            try:
                tarification = Tarifications.objects.get(id=tarification_id)
            except Tarifications.DoesNotExist:
                self.errors.append({
                    'detail': "Tarifikatsiya topilmadi",
                    'tarification_id': tarification_id
                })
                continue

            # is_own_task = item.get('is_own_task', True)
            # if is_own_task and tarification.user_id != employee_id:
            #     self.errors.append({
            #         'detail': "Bu tarifikatsiya boshqa hodimga biriktirilgan",
            #         'employee_id': employee_id,
            #         'tarification_id': tarification_id
            #     })

    def _validate_quantity(self):
        for item in self.data:
            quantity = item.get('quantity')
            tarification_id = item.get('tarification')

            if not (quantity and tarification_id):
                continue

            if quantity < 0:
                self.errors.append({
                    'detail': "Miqdor manfiy bo'lishi mumkin emas",
                    'quantity': quantity
                })
                continue

            try:
                # Tarifikatsiya va unga bog'liq OrderModel ma'lumotlarini olish
                tarification = Tarifications.objects.select_related(
                    'tarification_category__submodel__order_model'
                ).get(id=tarification_id)

                order_model = tarification.tarification_category.submodel.order_model

                # OrderModel uchun jami quantity
                total_size_quantity = order_model.order_models_sizes.aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                )['total']

                # Shu tarifikatsiya bo'yicha bajarilgan ishlar miqdori
                completed_quantity = DailyWork.objects.filter(
                    tarification=tarification
                ).aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                )['total']

                # Qolgan miqdor
                remaining_quantity = total_size_quantity - completed_quantity

                # Yangi miqdor qolgan miqdordan oshib ketmasligi kerak
                if quantity > remaining_quantity:
                    self.errors.append({
                        'detail': "Kiritilgan miqdor qolgan miqdordan oshib ketdi",
                        'tarification_id': tarification_id,
                        'kiritilgan_miqdor': quantity,
                        'qolgan_miqdor': remaining_quantity,
                        'jami_miqdor': total_size_quantity,
                        'bajarilgan_miqdor': completed_quantity
                    })
                    continue

                # Agar o'zining ishi bo'lmasa, tegishli ishchining normasi borligini tekshirish
                if not item.get('is_own_task', True):
                    original_work = DailyWork.objects.filter(
                        tarification=tarification,
                        employee=tarification.user,
                        is_own_task=True
                    ).aggregate(
                        total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                    )['total']

                    if original_work <= 0:
                        self.errors.append({
                            'detail': "Bu ishni bajarish uchun avval ish egasi o'z normasini kiritishi kerak",
                            'tarification_id': tarification_id,
                            'original_employee': tarification.user.name
                        })
                        continue

            except Tarifications.DoesNotExist:
                self.errors.append({
                    'detail': "Tarifikatsiya topilmadi",
                    'tarification_id': tarification_id
                })
                continue
            except Exception as e:
                self.errors.append({
                    'detail': f"Miqdorni tekshirishda xatolik: {str(e)}",
                    'tarification_id': tarification_id
                })



class DailyWorkUpdateValidator:
    def __init__(self, instance, data):
        self.instance = instance
        self.data = data
        self.errors = []

    def validate(self):
        self._validate_base_data()
        self._validate_employee_status()
        self._validate_employee_attendance()
        self._validate_quantity()

        if self.errors:
            raise ValidationError({
                'detail': "Validatsiya xatoliklari mavjud",
                'errors': self.errors
            })
        return True

    def _validate_base_data(self):
        if 'quantity' not in self.data:
            self.errors.append({
                'detail': "Miqdor ko'rsatilishi shart"
            })

    def _validate_employee_status(self):
        employee = self.instance.employee

        if employee.status == 'kicked':
            self.errors.append({
                'detail': "Ishdan ketgan hodimning ma'lumotlarini o'zgartirib bo'lmaydi"
            })

        # if employee.status == 'reserv':
        #     self.errors.append({
        #         'detail': "Rezerv hodimning ma'lumotlarini o'zgartirib bo'lmaydi"
        #     })
        #
        # if employee.type == 'aup':
        #     self.errors.append({
        #         'detail': "AUP hodimning ma'lumotlarini o'zgartirib bo'lmaydi"
        #     })
        #
        # if employee.payment_type == 'hourly':
        #     self.errors.append({
        #         'detail': "Soatbay to'lov oluvchi hodimning ma'lumotlarini o'zgartirib bo'lmaydi"
        #     })

    def _validate_employee_attendance(self):
        """Hodimning shu kundagi davomatini tekshirish"""
        employee = self.instance.employee
        daily_work_date = self.instance.date

        attendance = Attendance.objects.filter(
            employee=employee,
            date=daily_work_date
        ).first()

        if not attendance:
            self.errors.append({
                'detail': f"{daily_work_date} sanada hodim ishga kelmagan",
                'employee_id': employee.id,
                'date': daily_work_date
            })
            return

        if attendance.status == 'ABSENT':
            self.errors.append({
                'detail': f"{daily_work_date} sanada hodim ishga kelmagan (ABSENT)",
                'employee_id': employee.id,
                'date': daily_work_date
            })
            return

        # Ish vaqtini tekshirish
        if not attendance.check_in:
            self.errors.append({
                'detail': f"{daily_work_date} sanada hodimning kirish vaqti mavjud emas",
                'employee_id': employee.id,
                'date': daily_work_date
            })

    def _validate_quantity(self):
        quantity = self.data.get('quantity')
        if not quantity:
            return

        if quantity < 0:
            self.errors.append({
                'detail': "Miqdor manfiy bo'lishi mumkin emas",
                'quantity': quantity
            })
            return

        try:
            # Eski miqdorni saqlash
            old_quantity = self.instance.quantity

            # Tarifikatsiya va OrderModel ma'lumotlarini olish
            order_model = self.instance.tarification.tarification_category.submodel.order_model

            # OrderModel uchun jami quantity
            total_size_quantity = order_model.order_models_sizes.aggregate(
                total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
            )['total']

            # Shu tarifikatsiya bo'yicha bajarilgan ishlar miqdori (o'zimnikidan tashqari)
            completed_quantity = DailyWork.objects.filter(
                tarification=self.instance.tarification
            ).exclude(
                id=self.instance.id  # O'zimnikini hisobga olmaymiz
            ).aggregate(
                total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
            )['total']

            # Qolgan miqdor (o'zimnikini ham qo'shib)
            remaining_quantity = total_size_quantity - completed_quantity

            # Yangi miqdor qolgan miqdordan oshib ketmasligi kerak
            if quantity > (remaining_quantity + old_quantity):  # old_quantity ni qo'shamiz
                self.errors.append({
                    'detail': "Kiritilgan miqdor qolgan miqdordan oshib ketdi",
                    'tarification_id': self.instance.tarification_id,
                    'kiritilgan_miqdor': quantity,
                    'qolgan_miqdor': remaining_quantity + old_quantity,
                    'jami_miqdor': total_size_quantity,
                    'bajarilgan_miqdor': completed_quantity,
                    'avvalgi_miqdor': old_quantity
                })
                return

            # Agar o'zining ishi bo'lmasa
            if not self.instance.is_own_task:
                original_work = DailyWork.objects.filter(
                    tarification=self.instance.tarification,
                    employee=self.instance.tarification.user,
                    is_own_task=True
                ).aggregate(
                    total=Coalesce(Cast(Sum('quantity'), output_field=FloatField()), 0.0)
                )['total']

                if original_work <= 0:
                    self.errors.append({
                        'detail': "Bu ishni o'zgartirish uchun avval ish egasi o'z normasini kiritishi kerak",
                        'tarification_id': self.instance.tarification_id,
                        'original_employee': self.instance.tarification.user.name
                    })
                    return

                # Yangi miqdor ish egasining miqdoridan oshib ketmasligi kerak
                if quantity > original_work:
                    self.errors.append({
                        'detail': "Kiritilgan miqdor ish egasining miqdoridan oshib ketdi",
                        'tarification_id': self.instance.tarification_id,
                        'kiritilgan_miqdor': quantity,
                        'ish_egasi_miqdori': original_work,
                        'ish_egasi': self.instance.tarification.user.name
                    })

        except Exception as e:
            self.errors.append({
                'detail': f"Miqdorni tekshirishda xatolik: {str(e)}"
            })