from calendar import monthrange
from datetime import datetime
from decimal import Decimal

from django.db import transaction, models
from django.db.models import Sum, Count, F, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import TransportRole, TransportRole2
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.transport import MonthSerializer, TransportMonthlySerializer, \
    TransportAttendanceSerializer, TransportSerializer, TransportPaymentSerializer
from employer.models.Transport import Month, TransportAttendance, TransportPayment, TransportMonthly, Transport


class BaseTransportView(APIView):
    """Barcha transport boshqaruvi uchun asosiy ko'rinish"""

    # Autentifikatsiya va ruxsat tekshirishlarini qo'shing
    permission_classes = [TransportRole]
    authentication_classes = [PHPJWTAuthentication]


# ========================= Oylar boshqaruvi =========================
class MonthCreateView(BaseTransportView):
    """Oylar ro'yxatini ko'rish va yangi oy yaratish"""
    model = Month

    @transaction.atomic
    def post(self, request):
        """Yangi oy yaratish"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id  # Branch ID'ni requestdan olish
            print(data)

            serializer = MonthSerializer(data=data, context={'request': request})

            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data, status=status.HTTP_201_CREATED)

            return ApiResponse.success(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    def get(self, request):
        """Yangi oy yaratish"""
        try:
            months = Month.objects.filter(branch_id=request.branch_id).all()
            serializer = MonthSerializer(months, many=True)

            return Response(serializer.data)


        except Exception as e:
            return ApiResponse.error(str(e))


class YearsListView(BaseTransportView):

    def get(self, request):
        try:
            branch_id = request.branch_id
            all_years = Month.objects.filter(branch_id=branch_id).values('year').distinct().order_by(
                'year').values_list('year', flat=True)

            print(all_years)
            return ApiResponse.success(all_years)

        except Exception as e:
            return ApiResponse.error(str(e))


class ByYearDeteil(BaseTransportView):
    """Yillar buyicha alumot olish"""

    def get(self, request):
        try:
            branch_id = request.branch_id
            year = request.query_params.get('year')
            if not year:
                return ApiResponse.error('year required')

            # Barcha oylarni olish
            month_list = Month.objects.filter(branch_id=branch_id, year=year).order_by('month')

            # Transport-monthly ma'lumotlarini oldindan tayyorlash
            transport_monthlies_prefetch = TransportMonthly.objects.annotate(
                attendance_days=Count('transportattendance', filter=Q(transportattendance__is_present=True))
            ).prefetch_related(
                Prefetch(
                    'transportattendance_set',
                    queryset=TransportAttendance.objects.select_related('checked_by'),
                    to_attr='attendance_list'
                ),
                Prefetch(
                    'transportpayment_set',
                    queryset=TransportPayment.objects.select_related('paid_by'),
                    to_attr='payment_list'
                )
            ).order_by('created_at')

            # Oylarni alohida prefetch qilish
            months = month_list.prefetch_related(
                Prefetch('transport_monthly', queryset=transport_monthlies_prefetch, to_attr='prefetched_transports')
            )

            # Har bir oy uchun ma'lumotlarni tayyorlash
            data = {"months": []}

            for month in months:
                # Oylik umumiy ma'lumotlar
                month_data = {
                    'id': month.id,
                    'month_name': month.get_month_display(),
                    "month_number": month.month,
                    'is_closed': month.is_closed,
                    'total_agreed_amount': month.get_total_agreed_amount(),
                    'total_paid_amount': month.get_total_paid_amount(),
                    'total_fuel_amount': month.get_total_fuel_amount(),
                    'total_paid_advaced_amount': month.get_total_advaced_amount(),
                    'total_paid_salary': month.get_totat_salary(),
                    'total_paid_other': month.get_totat_other(),
                    'related_transport': []
                }

                # Har bir transport uchun ma'lumotlar tayyorlash
                for transport in month.prefetched_transports:
                    # To'lovlar uchun ma'lumotlar
                    advance_sum = sum(p.amount for p in transport.payment_list if p.payment_type == 'ADVANCE') or 0
                    salary_sum = sum(p.amount for p in transport.payment_list if p.payment_type == 'SALARY') or 0
                    other_sum = sum(p.amount for p in transport.payment_list if p.payment_type == 'OTHER') or 0

                    # Davomat kunlari
                    attendance_count = len([a for a in transport.attendance_list if a.is_present])
                    total_fuel_conunt = len([a for a in transport.attendance_list if a.fuel_amount > 0])
                    # Umumiy yig'ilishi kerak summa
                    total_earned = attendance_count * transport.agreed_amount

                    # To'lovlar ma'lumotlari
                    payments_data = [{
                        'id': payment.id,
                        'amount': payment.amount,
                        'type': payment.payment_type,
                        'payment_date': payment.payment_date,
                        'notes': payment.notes,
                        'paid_by': payment.paid_by.name if payment.paid_by else None,
                    } for payment in transport.payment_list]

                    # Davomat ma'lumotlari
                    attendance_data = [{
                        "attendance_id": day.id,
                        'date': day.date,
                        'is_present': day.is_present,
                        'fuel_amount': day.fuel_amount,
                        'checked_by': day.checked_by.name if day.checked_by else None,
                    } for day in transport.attendance_list]

                    # Transport ma'lumotini qo'shish
                    transport_data = {
                        'transport_monthly': transport.id,
                        'transport_id': transport.transport_id,
                        'transport_model': transport.transport.name,
                        'transport_code': transport.transport.state_number,
                        'driver_name': transport.transport.driver_name,
                        'agreed_amount': transport.agreed_amount,
                        'total_paid': transport.total_paid,
                        'is_active': transport.is_active,
                        'total_fuel': transport.total_fuel,
                        'total_attandance': attendance_count,
                        'fuel_days': total_fuel_conunt,
                        'remain': transport.get_remaining_amount(),
                        'payments': payments_data,
                        'attandance': {
                            'days': attendance_data,
                            'some_calculations': {
                                'attendance_count': attendance_count,
                                'total_earned': total_earned,
                                'total_advance': advance_sum,
                                'total_payed': salary_sum,
                                'other': other_sum,
                                'total_remaing': (total_earned + transport.total_fuel) - (
                                        advance_sum + salary_sum + other_sum),
                            }
                        },
                    }

                    month_data['related_transport'].append(transport_data)

                # Oyni natijaga qo'shish
                data['months'].append(month_data)

            return ApiResponse.success(data)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return ApiResponse.error(str(e))


class TransporConnectMonth(BaseTransportView):
    """Transport oylik ma'lumotlari ro'yxatini ko'rish va yaratish"""

    @transaction.atomic
    def post(self, request):
        """Yangi transport oylik ma'lumotini yaratish"""
        try:
            print(request.data)
            serializer = TransportMonthlySerializer(data=request.data)
            if serializer.is_valid():
                # Oy yopilgan bo'lsa, yangi ma'lumot yaratish mumkin emas
                month_id = request.data.get('month')
                month = get_object_or_404(Month, pk=month_id)
                if month.is_closed:
                    return ApiResponse.error(
                        {"error": "Yopilgan oyga ma'lumot qo'shish mumkin emas"},
                        status=status.HTTP_400_BAD_REQUEST
                    )

                serializer.save()
                return ApiResponse.success(serializer.data, status=status.HTTP_201_CREATED)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk=None):
        """Transport oylik ma'lumotini qisman yangilash"""
        try:
            # Transport monthly obyektini olish
            transport_monthly = get_object_or_404(TransportMonthly, pk=pk)

            # Oy yopilgan bo'lsa, o'zgartirish mumkin emas
            if transport_monthly.month.is_closed:
                return ApiResponse.error(
                    {"error": "Yopilgan oyga tegishli ma'lumotni o'zgartirish mumkin emas"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Ma'lumotlarni qisman yangilash
            serializer = TransportMonthlySerializer(
                transport_monthly,
                data=request.data,
                partial=True
            )

            if serializer.is_valid():
                serializer.save()

                # Qayta so'rov yuborish va to'liq ma'lumotlarni olish
                updated_instance = TransportMonthly.objects.annotate(
                    calculated_paid=Sum('transportpayment__amount', default=0),
                    calculated_fuel=Sum('transportattendance__fuel_amount',
                                        filter=models.Q(transportattendance__is_present=True), default=0),
                    attendance_count=Count('transportattendance',
                                           filter=models.Q(transportattendance__is_present=True)),
                    calculated_remaining=F('agreed_amount') * F('attendance_count') - Sum('transportpayment__amount',
                                                                                          default=0)
                ).get(pk=pk)

                updated_serializer = TransportMonthlySerializer(updated_instance)
                return ApiResponse.success(updated_serializer.data)

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return ApiResponse.error(str(e))


class TransportAttendanceView(BaseTransportView):
    """Transport davomat ma'lumotlari uchun POST va PATCH metodlari"""

    @transaction.atomic
    def post(self, request):
        """Yangi transport davomat ma'lumotini yaratish"""
        try:
            data = request.data.copy()

            # Transport oyligini tekshirish
            transport_monthly_id = data.get('transport_monthly')
            transport_monthly = get_object_or_404(TransportMonthly, pk=transport_monthly_id)

            # Filial tekshirish
            if transport_monthly.month.branch_id != request.branch_id:
                return ApiResponse.error(
                    "Faqat o'z filialingiz ma'lumotlarini yarata olasiz",
                    status=status.HTTP_403_FORBIDDEN
                )

            # Oy yopilgan bo'lsa, yangi ma'lumot yaratish mumkin emas
            if transport_monthly.month.is_closed:
                return ApiResponse.error(
                    "Yopilgan oyga ma'lumot qo'shish mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # Sanani tekshirish
            date_str = data.get('date') or data.get('date_str')
            if date_str:
                try:
                    # ISO formatdagi sanani datetime ga o'girish
                    date = datetime.strptime(date_str, '%Y-%m-%d').date()

                    # Ayni oyga tegishli ekanligi
                    month_year = date.year
                    month_month = date.month

                    if transport_monthly.month.year != month_year or transport_monthly.month.month != month_month:
                        return ApiResponse.error(
                            f"Sana ({date_str}) oy ma'lumotiga mos kelmaydi. Sana {transport_monthly.month} oyiga tegishli bo'lishi kerak",
                            status=status.HTTP_400_BAD_REQUEST
                        )
                except ValueError:
                    return ApiResponse.error(
                        "Noto'g'ri sana formati. YYYY-MM-DD formatida kiriting",
                        status=status.HTTP_400_BAD_REQUEST
                    )

            # Tekshiruvchini qo'shish
            if not data.get('checked_by'):
                data['checked_by'] = request.user.employee.id if hasattr(request.user, 'employee') else None

            # Validatsiya
            serializer = TransportAttendanceSerializer(data=data)
            if serializer.is_valid():
                attendance = serializer.save()

                # Umumiy summani yangilash
                transport_monthly.update_totals()

                return ApiResponse.success(serializer.data, status=status.HTTP_201_CREATED)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except ValueError as e:
            return ApiResponse.error(str(e), status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))


class TransportAttendanceDetailView(BaseTransportView):
    """Transport davomat ma'lumotini qisman yangilash (PATCH)"""

    @transaction.atomic
    def patch(self, request, pk):
        """
        Transport davomat ma'lumotini qisman yangilash.
        Faqat quyidagi maydonlarni o'zgartirish mumkin:
        - is_present (keldi/kelmadi holati)
        - fuel_amount (benzin miqdori)
        - notes (izohlar)
        """
        try:
            attendance = get_object_or_404(TransportAttendance, pk=pk)

            # Filial tekshirish
            if attendance.transport_monthly.month.branch_id != request.branch_id:
                return ApiResponse.error(
                    "Faqat o'z filialingiz ma'lumotlarini yangilashingiz mumkin",
                    status=status.HTTP_403_FORBIDDEN
                )

            # Oy yopilgan bo'lsa, yangilash mumkin emas
            if attendance.transport_monthly.month.is_closed:
                return ApiResponse.error(
                    "Yopilgan oyga tegishli ma'lumotlarni yangilash mumkin emas",
                    status=status.HTTP_400_BAD_REQUEST
                )

            data = request.data.copy()

            # Faqat ruxsat etilgan maydonlarni olib qolish
            allowed_fields = ['is_present', 'fuel_amount', 'notes']
            data_to_update = {k: v for k, v in data.items() if k in allowed_fields}

            # Agar bo'sh bo'lsa, xatolik qaytarish
            if not data_to_update:
                return ApiResponse.error(
                    "O'zgartirish uchun to'g'ri maydonlarni kiriting (is_present, fuel_amount, notes)",
                    status=status.HTTP_400_BAD_REQUEST
                )
            print("salomat")
            serializer = TransportAttendanceSerializer(attendance, data=data_to_update, partial=True)
            print("salomat")
            if serializer.is_valid():
                serializer.save()
                print("salomat")
                # Umumiy summani yangilash
                if not attendance.is_present:
                    attendance.fuel_amount = 0
                    attendance.save()
                attendance.transport_monthly.update_totals()
                print("salomat")
                return ApiResponse.success(serializer.data)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))


class TransportCRUDView(APIView):
    """Transport CRUD operatsiyalari uchun view"""
    permission_classes = [TransportRole]
    authentication_classes = [PHPJWTAuthentication]

    def get(self, request, pk=None):
        """
        Transport ma'lumotlarini olish.
        pk=None bo'lsa barcha transportlarni, aks holda bitta transportni
        barcha tegishli ma'lumotlari bilan qaytaradi.
        """
        try:
            branch_id = request.branch_id

            if pk:
                # Bitta transportni olish
                transport = get_object_or_404(Transport, pk=pk, branch_id=branch_id)

                # Asosiy ma'lumotlarni olish
                transport_data = TransportSerializer(transport).data

                # Statistik ma'lumotlar
                total_earnings = transport.get_total_earnings()
                total_paid = transport.get_total_paid()

                transport_data['total_earnings'] = total_earnings
                transport_data['total_paid'] = total_paid
                transport_data['balance'] = total_earnings - total_paid

                # Har bir oy bo'yicha ma'lumotlarni olish
                monthly_data = []
                transport_monthlies = TransportMonthly.objects.filter(transport=transport).order_by('-month__year',
                                                                                                    '-month__month')

                for tm in transport_monthlies:
                    # Davomatlar ma'lumotlarini olish
                    attendances = TransportAttendance.objects.filter(transport_monthly=tm)
                    attendance_data = []

                    for attendance in attendances:
                        attendance_data.append({
                            'id': attendance.id,
                            'date': attendance.date,
                            'is_present': attendance.is_present,
                            'fuel_amount': attendance.fuel_amount,
                            'notes': attendance.notes,
                            'checked_by': attendance.checked_by.name if attendance.checked_by else None,
                        })

                    # To'lovlar ma'lumotlarini olish
                    payments = TransportPayment.objects.filter(transport_monthly=tm)
                    payment_data = []

                    for payment in payments:
                        payment_data.append({
                            'id': payment.id,
                            'amount': payment.amount,
                            'payment_type': payment.payment_type,
                            'payment_date': payment.payment_date,
                            'notes': payment.notes,
                            'paid_by': payment.paid_by.name if payment.paid_by else None,
                        })

                    # To'lovlar statistikasi
                    advance_sum = payments.filter(payment_type='ADVANCE').aggregate(sum=Sum('amount'))[
                                      'sum'] or Decimal('0')
                    salary_sum = payments.filter(payment_type='SALARY').aggregate(sum=Sum('amount'))['sum'] or Decimal(
                        '0')
                    other_sum = payments.filter(payment_type='OTHER').aggregate(sum=Sum('amount'))['sum'] or Decimal(
                        '0')

                    # Davomat statistikasi
                    present_days = attendances.filter(is_present=True).count()
                    absent_days = attendances.filter(is_present=False).count()
                    total_fuel = attendances.aggregate(sum=Sum('fuel_amount'))['sum'] or Decimal('0')

                    # Oy ma'lumotlarini to'ldirish
                    monthly_info = {
                        'id': tm.id,
                        'month': {
                            'id': tm.month.id,
                            'year': tm.month.year,
                            'month': tm.month.month,
                            'month_name': dict(Month.MONTH_CHOICES).get(tm.month.month),
                            'is_closed': tm.month.is_closed,
                        },
                        'agreed_amount': tm.agreed_amount,
                        'is_active': tm.is_active,
                        'total_paid': tm.total_paid,
                        'total_fuel': tm.total_fuel,
                        'notes': tm.notes,

                        # Statistika
                        'attendance_stats': {
                            'present_days': present_days,
                            'absent_days': absent_days,
                            'total_days': present_days + absent_days,
                            'total_earned': Decimal(str(present_days)) * (tm.agreed_amount or Decimal('0')),
                            'total_fuel': total_fuel,
                        },

                        'payment_stats': {
                            'total_advance': advance_sum,
                            'total_salary': salary_sum,
                            'total_other': other_sum,
                            'total_paid': advance_sum + salary_sum + other_sum,
                            'remaining_to_pay': (present_days * tm.agreed_amount) - (
                                    advance_sum + salary_sum + other_sum),
                        },

                        # Bog'liq ma'lumotlar
                        'attendances': attendance_data,
                        'payments': payment_data,
                    }

                    monthly_data.append(monthly_info)

                # Umumiy ma'lumotlarni qo'shish
                transport_data['monthlies'] = monthly_data

                # Statistika va qo'shimcha ma'lumotlar
                transport_data['active_months_count'] = transport_monthlies.filter(is_active=True).count()
                transport_data['total_attendance_days'] = TransportAttendance.objects.filter(
                    transport_monthly__transport=transport,
                    is_present=True
                ).count()

                transport_data['total_fuel_amount'] = TransportAttendance.objects.filter(
                    transport_monthly__transport=transport
                ).aggregate(sum=Sum('fuel_amount'))['sum'] or 0

                # Oxirgi oylik ma'lumotlar
                latest_monthly = transport_monthlies.first()
                if latest_monthly:
                    transport_data['latest_monthly'] = {
                        'id': latest_monthly.id,
                        'month': {
                            'id': latest_monthly.month.id,
                            'year': latest_monthly.month.year,
                            'month': latest_monthly.month.month,
                            'month_name': dict(Month.MONTH_CHOICES).get(latest_monthly.month.month),
                        },
                        'agreed_amount': latest_monthly.agreed_amount,
                        'total_paid': latest_monthly.total_paid,
                    }

                return ApiResponse.success(transport_data)
            else:
                # Barcha transportlarni olish
                transports = Transport.objects.filter(branch_id=branch_id)

                # Filtrlash
                is_active = request.query_params.get('is_active')
                if is_active is not None:
                    transports = transports.filter(is_active=is_active == 'true')

                region = request.query_params.get('region')
                if region:
                    transports = transports.filter(region__icontains=region)

                driver = request.query_params.get('driver')
                if driver:
                    transports = transports.filter(driver_name__icontains=driver)

                serializer = TransportSerializer(transports, many=True)
                return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def post(self, request):
        """Yangi transport yaratish"""
        try:
            data = request.data.copy()
            data['branch'] = request.branch_id

            serializer = TransportSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, status=status.HTTP_201_CREATED)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """Transportni qisman yangilash"""
        try:
            branch_id = request.branch_id
            transport = get_object_or_404(Transport, pk=pk, branch_id=branch_id)

            serializer = TransportSerializer(transport, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))


class BaseTransportView(APIView):
    """Barcha transport view'lari uchun umumiy class"""
    permission_classes = [TransportRole2]
    authentication_classes = [PHPJWTAuthentication]

    def check_branch_access(self, request, obj_branch_id):
        """
        Filial huquqlarini tekshirish

        request: so'rov
        obj_branch_id: tekshirilayotgan obyekt filial id'si
        """
        if obj_branch_id != request.branch_id:
            return False
        return True


class BaseTransportView2(APIView):
    """Barcha transport view'lari uchun umumiy class"""
    permission_classes = [TransportRole]
    authentication_classes = [PHPJWTAuthentication]

    def check_branch_access(self, request, obj_branch_id):
        """
        Filial huquqlarini tekshirish

        request: so'rov
        obj_branch_id: tekshirilayotgan obyekt filial id'si
        """
        if obj_branch_id != request.branch_id:
            return False
        return True


class TransportPaymentCreateView(BaseTransportView):
    """Transport uchun to'lov yaratish"""

    @transaction.atomic
    def patch(self, request):
        """
        Transport uchun yangi to'lov yaratish.
        To'lov turlarini (ADVANCE, SALARY, OTHER) belgilash mumkin.
        """
        try:
            data = request.data

            # TransportMonthly mavjudligini tekshirish
            transport_monthly_id = data.get('transport_monthly')
            if not transport_monthly_id:
                return ApiResponse.error(
                    "transport_monthly maydoni talab qilinadi",
                    status=status.HTTP_400_BAD_REQUEST
                )

            transport_monthly = get_object_or_404(TransportMonthly, pk=transport_monthly_id)

            # Filial tekshirish
            if not self.check_branch_access(request, transport_monthly.month.branch_id):
                return ApiResponse.error(
                    "Faqat o'z filialingiz ma'lumotlarini o'zgartirishingiz mumkin",
                    status=status.HTTP_403_FORBIDDEN
                )

            # Oy yopilgan bo'lsa, to'lov qo'shib bo'lmaydi
            if transport_monthly.month.is_closed:
                return ApiResponse.error(
                    "Yopilgan oyga to'lov qo'shib bo'lmaydi",
                    status=status.HTTP_400_BAD_REQUEST
                )

            # To'lovchi (paid_by) ga joriy foydalanuvchini biriktirish
            data['paid_by'] = request.user.employee.id if hasattr(request.user, 'employee') else None

            # Sanani tekshirish va berish
            if not data.get('payment_date'):
                data['payment_date'] = timezone.now().date()

            # Umumiy to'lovlar va harajatlar tekshirish
            amount = Decimal(data.get('amount', 0))

            # Mavjud to'lovlar summasi
            existing_payments_total = TransportPayment.objects.filter(
                transport_monthly=transport_monthly
            ).aggregate(total=Sum('amount'))['total'] or 0

            # Haydovchi kelgan kunlar soni
            attendance_days = transport_monthly.get_attendance_days()

            # (Kelishilgan kunlik narx * kelgan kunlar soni) + benzin puli  = haydovchiga to'lanishi kerak summa
            expected_total = (attendance_days * transport_monthly.agreed_amount) + transport_monthly.total_fuel

            # Yangi to'lov bilan umumiy summa
            new_total_payments = existing_payments_total + amount

            # Agar yangi to'lov bilan umumiy summa haydovchiga to'lanishi kerak summadan oshib ketsa
            if new_total_payments > expected_total:
                return ApiResponse.error(
                    f"Umumiy to'lovlar summasi ({new_total_payments}) oylik harajat summasidan ({expected_total}) oshib ketadi. "
                    f"Maksimal qo'shish mumkin bo'lgan summa: {expected_total - existing_payments_total}",
                    status=status.HTTP_400_BAD_REQUEST
                )
            payment = TransportPayment.objects.filter(
                transport_monthly=data['transport_monthly'],
                payment_type=data['payment_type'],
                payment_date=data['payment_date']
            ).first()
            if payment:
                payment.amount=data['amount']
                payment.notes = data['notes']
                payment.paid_by_id = request.user.employee.id if hasattr(request.user, 'employee') else None
                payment.save()
                return ApiResponse.success(
                    TransportPaymentSerializer(payment).data,
                    message="To'lov muvaffaqiyatli qo'shildi"
                )
            serializer = TransportPaymentSerializer(data=data)
            if serializer.is_valid():
                payment = serializer.save()

                # Umumiy to'langanlar summasi yangilash
                transport_monthly.update_totals()

                return ApiResponse.success(
                    TransportPaymentSerializer(payment).data,
                    message="To'lov muvaffaqiyatli qo'shildi"
                )

            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            return ApiResponse.error(str(e))

    # @transaction.atomic
    # def patch(self, request, pk):
    #     """
    #     Transport to'lovini qisman yangilash.
    #     Faqat quyidagi maydonlarni o'zgartirish mumkin:
    #     - amount (summa)
    #     - payment_type (to'lov turi)
    #     - payment_date (to'lov sanasi)
    #     - notes (izohlar)
    #     """
    #     try:
    #         payment = get_object_or_404(TransportPayment, pk=pk)
    #
    #         # Filial tekshirish
    #         if not self.check_branch_access(request, payment.transport_monthly.month.branch_id):
    #             return ApiResponse.error(
    #                 "Faqat o'z filialingiz ma'lumotlarini o'zgartirishingiz mumkin",
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #
    #         # Oy yopilgan bo'lsa, yangilash mumkin emas
    #         if payment.transport_monthly.month.is_closed:
    #             return ApiResponse.error(
    #                 "Yopilgan oyga tegishli to'lovlarni o'zgartirish mumkin emas",
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )
    #
    #         data = request.data.copy()
    #
    #         # Faqat ruxsat etilgan maydonlarni olib qolish
    #         allowed_fields = ['amount', 'payment_type', 'payment_date', 'notes']
    #         data_to_update = {k: v for k, v in data.items() if k in allowed_fields}
    #
    #         # Agar bo'sh bo'lsa, xatolik qaytarish
    #         if not data_to_update:
    #             return ApiResponse.error(
    #                 "O'zgartirish uchun to'g'ri maydonlarni kiriting (amount, payment_type, payment_date, notes)",
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )
    #
    #         # Agar amount o'zgartirilayotgan bo'lsa
    #         if 'amount' in data_to_update:
    #             new_amount = Decimal(data_to_update['amount'])
    #             old_amount = payment.amount
    #
    #             # Mavjud to'lovlar summasi (o'zgartirilayotgan to'lov summasi bundan mustasno)
    #             existing_payments_total = TransportPayment.objects.filter(
    #                 transport_monthly=payment.transport_monthly
    #             ).exclude(pk=payment.pk).aggregate(total=Sum('amount'))['total'] or 0
    #
    #             # Haydovchi kelgan kunlar soni
    #             attendance_days = payment.transport_monthly.get_attendance_days()
    #
    #             # Kelishilgan kunlik narx * kelgan kunlar soni + benzin puli  = haydovchiga to'lanishi kerak summa
    #             expected_total = (
    #                                      attendance_days * payment.transport_monthly.agreed_amount) + payment.transport_monthly.total_fuel
    #
    #             # Yangi to'lov bilan umumiy summa
    #             new_total_payments = existing_payments_total + new_amount
    #
    #             # Agar yangi to'lov bilan umumiy summa haydovchiga to'lanishi kerak summadan oshib ketsa
    #             if new_total_payments > expected_total:
    #                 return ApiResponse.error(
    #                     f"Umumiy to'lovlar summasi ({new_total_payments}) oylik harajat summasidan ({expected_total}) oshib ketadi. "
    #                     f"Maksimal qo'yish mumkin bo'lgan summa: {expected_total - existing_payments_total}",
    #                     status=status.HTTP_400_BAD_REQUEST
    #                 )
    #
    #         serializer = TransportPaymentSerializer(payment, data=data_to_update, partial=True)
    #
    #         if serializer.is_valid():
    #             updated_payment = serializer.save()
    #
    #             # To'lovchi (paid_by) ga joriy foydalanuvchini biriktirish
    #             if hasattr(request.user, 'employee'):
    #                 updated_payment.paid_by = request.user.employee
    #                 updated_payment.save()
    #
    #             # Umumiy to'langanlar summasi yangilash
    #             payment.transport_monthly.update_totals()
    #
    #             return ApiResponse.success(
    #                 TransportPaymentSerializer(updated_payment).data,
    #                 message="To'lov muvaffaqiyatli yangilandi"
    #             )
    #
    #         return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    #
    #     except Exception as e:
    #         return ApiResponse.error(str(e))
    #
    # @transaction.atomic
    # def delete(self, request, pk):
    #     """
    #     Transport to'lovini o'chirish.
    #     To'lov faqat unga tegishli oy yopilmagan bo'lsagina o'chirilishi mumkin.
    #     """
    #     try:
    #         payment = get_object_or_404(TransportPayment, pk=pk)
    #
    #         # Filial tekshirish
    #         if not self.check_branch_access(request, payment.transport_monthly.month.branch_id):
    #             return ApiResponse.error(
    #                 "Faqat o'z filialingiz ma'lumotlarini o'zgartirishingiz mumkin",
    #                 status=status.HTTP_403_FORBIDDEN
    #             )
    #
    #         # Oy yopilgan bo'lsa, o'chirish mumkin emas
    #         if payment.transport_monthly.month.is_closed:
    #             return ApiResponse.error(
    #                 "Yopilgan oyga tegishli to'lovlarni o'chirish mumkin emas",
    #                 status=status.HTTP_400_BAD_REQUEST
    #             )
    #
    #         # Oxirgi o'zgartirilgan payment ma'lumotlarini saqlab qo'yish
    #         transport_monthly = payment.transport_monthly
    #         payment_data = TransportPaymentSerializer(payment).data
    #
    #         # To'lovni o'chirish
    #         payment.delete()
    #
    #         # Umumiy to'langanlar summasini yangilash
    #         transport_monthly.update_totals()
    #
    #         return ApiResponse.success(
    #             {
    #                 "deleted_payment": payment_data,
    #                 "transport_monthly_id": transport_monthly.id,
    #                 "remaining_payments_count": transport_monthly.transportpayment_set.count()
    #             },
    #             message="To'lov muvaffaqiyatli o'chirildi"
    #         )
    #
    #     except Exception as e:
    #         return ApiResponse.error(str(e))


class MonthCloseView(BaseTransportView):
    """Oyni yopish/ochish"""

    @transaction.atomic
    def patch(self, request, pk):
        """
        Oyni yopish yoki ochish.
        Oy yopilgandan so'ng, unga tegishli ma'lumotlarni
        o'zgartirish mumkin bo'lmaydi.
        """
        try:
            month = get_object_or_404(Month, pk=pk)

            # Filial tekshirish
            if not self.check_branch_access(request, month.branch_id):
                return ApiResponse.error(
                    "Faqat o'z filialingiz oylarini yopishingiz mumkin",
                    status=status.HTTP_403_FORBIDDEN
                )

            # is_closed qiymatini o'zgartirish
            current_status = month.is_closed
            month.is_closed = not current_status
            month.save()

            action = "yopildi" if month.is_closed else "ochildi"

            return ApiResponse.success(
                MonthSerializer(month).data,
                message=f"Oy muvaffaqiyatli {action}"
            )

        except Exception as e:
            return ApiResponse.error(str(e))


class TransportAnnualStatisticsView(BaseTransportView2):
    """Yillar kesimida transport statistikasi"""

    def get(self, request, year=None):
        """
        Yil bo'yicha transport statistikasini qaytaradi.
        Agar yil ko'rsatilmasa, joriy yil qabul qilinadi.
        """
        try:
            if not year:
                year = timezone.now().year

            # Filial bo'yicha filtrlash
            branch_id = request.branch_id

            # Yil bo'yicha oylarni olish
            months = Month.objects.filter(
                year=year,
                branch_id=branch_id
            ).order_by('month')

            if not months.exists():
                return ApiResponse.success(
                    {"detail": f"{year} yil uchun ma'lumotlar topilmadi"},
                    status=status.HTTP_404_NOT_FOUND
                )

            # Natija uchun bo'sh dict yaratish
            result = {
                "year": year,
                "total_stats": {
                    "total_transport_count": 0,
                    "total_agreed_amount": 0,
                    "total_paid_amount": 0,
                    "total_fuel_amount": 0,
                    "total_advance_amount": 0,
                    "total_salary_amount": 0,
                    "total_other_amount": 0,
                    "total_driver_earnings": 0,  # Haydovchilar umumiy ishlab topgan pul
                    "total_fuel_plus_earnings": 0,  # Benzin + haydovchilar ishlab topgan pul
                    "total_remaining_debt": 0  # Qoldiq qarzdorlik
                },
                "monthly_stats": []
            }

            # Har bir oy uchun statistika
            for month in months:
                # Asosiy statistikalarni olish
                transport_count = month.get_transport_count()
                agreed_amount = float(month.get_total_agreed_amount())
                paid_amount = float(month.get_total_paid_amount())
                fuel_amount = float(month.get_total_fuel_amount())
                advance_amount = float(month.get_total_advaced_amount())
                salary_amount = float(month.get_totat_salary())
                other_amount = float(month.get_totat_other())

                # Qo'shimcha statistikalarni hisoblash
                # Haydovchilar ishlab topgan pul - kelishilgan summa asosida
                driver_earnings = agreed_amount

                # Benzin + haydovchilar ishlab topgan pul
                fuel_plus_earnings = fuel_amount + driver_earnings

                # Qoldiq qarzdorlik (ishlab topilgan - to'langan)
                remaining_debt = fuel_plus_earnings - paid_amount

                month_stats = {
                    "month": month.month,
                    "month_name": month.get_month_display() if hasattr(month, 'get_month_display') else dict(
                        Month.MONTH_CHOICES).get(month.month),
                    "is_closed": month.is_closed,
                    "transport_count": transport_count,
                    "agreed_amount": agreed_amount,
                    "paid_amount": paid_amount,
                    "fuel_amount": fuel_amount,
                    "advance_amount": advance_amount,
                    "salary_amount": salary_amount,
                    "other_amount": other_amount,
                    "driver_earnings": driver_earnings,  # Haydovchilar ishlab topgan pul
                    "fuel_plus_earnings": fuel_plus_earnings,  # Benzin + haydovchilar ishlab topgan pul
                    "remaining_debt": remaining_debt  # Qoldiq qarzdorlik
                }

                # Umumiy statistikaga qo'shish
                result["total_stats"]["total_transport_count"] += month_stats["transport_count"]
                result["total_stats"]["total_agreed_amount"] += month_stats["agreed_amount"]
                result["total_stats"]["total_paid_amount"] += month_stats["paid_amount"]
                result["total_stats"]["total_fuel_amount"] += month_stats["fuel_amount"]
                result["total_stats"]["total_advance_amount"] += month_stats["advance_amount"]
                result["total_stats"]["total_salary_amount"] += month_stats["salary_amount"]
                result["total_stats"]["total_other_amount"] += month_stats["other_amount"]
                result["total_stats"]["total_driver_earnings"] += month_stats["driver_earnings"]
                result["total_stats"]["total_fuel_plus_earnings"] += month_stats["fuel_plus_earnings"]
                result["total_stats"]["total_remaining_debt"] += month_stats["remaining_debt"]

                result["monthly_stats"].append(month_stats)

            # Transport turlari bo'yicha statistika
            transport_types = Transport.objects.filter(
                branch_id=branch_id,
                transportmonthly__month__year=year
            ).values('name').annotate(
                count=Count('id', distinct=True)
            )

            result["transport_types"] = list(transport_types)

            return ApiResponse.success(result)

        except Exception as e:
            return ApiResponse.error(str(e))


class TransportMonthlyStatisticsView(BaseTransportView2):
    """Bitta oy uchun transport statistikasi"""

    def get(self, request, month_id):
        """
        Bir oy uchun batafsil transport statistikasini qaytaradi.
        """
        try:
            month = get_object_or_404(Month, pk=month_id)

            # Filial tekshirish
            if not self.check_branch_access(request, month.branch_id):
                return ApiResponse.error(
                    "Faqat o'z filialingiz ma'lumotlarini ko'rishingiz mumkin",
                    status=status.HTTP_403_FORBIDDEN
                )

            transport_monthly_list = TransportMonthly.objects.filter(
                month=month
            ).select_related('transport')

            # Umumiy statistika
            total_stats = {
                "total_transport_count": transport_monthly_list.count(),
                "total_agreed_amount": 0,
                "total_paid_amount": 0,
                "total_fuel_amount": 0,
                "total_advance_amount": 0,
                "total_salary_amount": 0,
                "total_other_amount": 0,
                "total_attendance_days": 0,
                "total_driver_earnings": 0,  # Haydovchilarning jami daromadi
                "total_fuel_plus_earnings": 0,  # Benzin + daromad
                "total_remaining_debt": 0,  # Qoldiq qarzdorlik
                "total_avg_daily_payment": 0,  # O'rtacha kunlik to'lov
                "total_avg_per_transport": 0,  # Transport boshiga o'rtacha to'lov
                "total_attendance_percentage": 0,  # Davomat foizi
                "total_payment_completion": 0,  # To'lovlar bajarilish foizi
            }

            # Oyning kun soni (haqiqiy kalendar kunlar)
            days_in_month = monthrange(month.year, month.month)[1]

            # Har bir transport uchun statistika
            transport_stats = []

            for tm in transport_monthly_list:
                # To'lov turlari bo'yicha summalar
                payments = TransportPayment.objects.filter(transport_monthly=tm)
                advance_amount = payments.filter(payment_type='ADVANCE').aggregate(total=Sum('amount'))['total'] or 0
                salary_amount = payments.filter(payment_type='SALARY').aggregate(total=Sum('amount'))['total'] or 0
                other_amount = payments.filter(payment_type='OTHER').aggregate(total=Sum('amount'))['total'] or 0

                # Davomat kunlari
                attendance_days = tm.get_attendance_days()

                # Haydovchi daromadi hisoblash (kelishilgan summa * kelgan kunlar)
                driver_earnings = float(tm.agreed_amount) * attendance_days

                # Benzin + daromad
                fuel_plus_earnings = float(tm.total_fuel) + driver_earnings

                # Qoldiq qarzdorlik
                remaining_debt = fuel_plus_earnings - float(tm.total_paid)

                # Kunlik o'rtacha to'lov
                avg_daily_payment = float(tm.total_paid) / attendance_days if attendance_days > 0 else 0

                # Davomat foizi
                attendance_percentage = (attendance_days / days_in_month) * 100 if days_in_month > 0 else 0

                # To'lovlar bajarilish foizi
                payment_completion = (float(tm.total_paid) / driver_earnings) * 100 if driver_earnings > 0 else 0

                transport_stat = {
                    "transport_id": tm.transport.id,
                    "transport_name": tm.transport.name,
                    "driver_name": tm.transport.driver_name,
                    "state_number": tm.transport.state_number,
                    "region": tm.transport.region,
                    "capacity": tm.transport.capacity,
                    "agreed_amount": float(tm.agreed_amount),
                    "paid_amount": float(tm.total_paid),
                    "fuel_amount": float(tm.total_fuel),
                    "advance_amount": float(advance_amount),
                    "salary_amount": float(salary_amount),
                    "other_amount": float(other_amount),
                    "attendance_days": attendance_days,
                    "remaining_amount": float(tm.get_remaining_amount()),
                    "driver_earnings": driver_earnings,  # Haydovchi daromadi
                    "fuel_plus_earnings": fuel_plus_earnings,  # Benzin + daromad
                    "remaining_debt": remaining_debt,  # Qoldiq qarzdorlik
                    "avg_daily_payment": avg_daily_payment,  # Kunlik o'rtacha to'lov
                    "attendance_percentage": attendance_percentage,  # Davomat foizi
                    "payment_completion": payment_completion,  # To'lovlar bajarilish foizi
                    "fuel_per_day": float(tm.total_fuel) / attendance_days if attendance_days > 0 else 0,
                    # Kunlik benzin xarajati
                }

                transport_stats.append(transport_stat)

                # Umumiy statistikaga qo'shish
                total_stats["total_agreed_amount"] += transport_stat["agreed_amount"]
                total_stats["total_paid_amount"] += transport_stat["paid_amount"]
                total_stats["total_fuel_amount"] += transport_stat["fuel_amount"]
                total_stats["total_advance_amount"] += transport_stat["advance_amount"]
                total_stats["total_salary_amount"] += transport_stat["salary_amount"]
                total_stats["total_other_amount"] += transport_stat["other_amount"]
                total_stats["total_attendance_days"] += attendance_days
                total_stats["total_driver_earnings"] += driver_earnings
                total_stats["total_fuel_plus_earnings"] += fuel_plus_earnings
                total_stats["total_remaining_debt"] += remaining_debt

            # O'rtacha qiymatlarni hisoblash
            transport_count = len(transport_stats)
            if transport_count > 0:
                total_stats["total_avg_daily_payment"] = total_stats["total_paid_amount"] / total_stats[
                    "total_attendance_days"] if total_stats["total_attendance_days"] > 0 else 0
                total_stats["total_avg_per_transport"] = total_stats["total_paid_amount"] / transport_count
                total_stats["total_attendance_percentage"] = (total_stats["total_attendance_days"] / (
                        days_in_month * transport_count)) * 100 if days_in_month > 0 else 0
                total_stats["total_payment_completion"] = (total_stats["total_paid_amount"] / total_stats[
                    "total_driver_earnings"]) * 100 if total_stats["total_driver_earnings"] > 0 else 0

            # Natija
            result = {
                "month": {
                    "id": month.id,
                    "year": month.year,
                    "month": month.month,
                    "month_name": month.get_month_display() if hasattr(month, 'get_month_display') else dict(
                        Month.MONTH_CHOICES).get(month.month),
                    "is_closed": month.is_closed,
                    "days_in_month": days_in_month,  # Oy kunlari soni
                },
                "total_stats": total_stats,
                "transport_stats": transport_stats
            }

            return ApiResponse.success(result)

        except Exception as e:
            return ApiResponse.error(str(e))


class TransportTrendsView(BaseTransportView2):
    """Transport xarajatlari trendlari"""

    def get(self, request):
        """
        Berilgan yil uchun transport xarajatlari trendlarini qaytaradi
        va kelajak uchun bashoratlar qo'shadi.
        """
        try:
            branch_id = request.branch_id

            # So'rovdan yilni olish (agar berilmagan bo'lsa, joriy yilni ishlatish)
            requested_year = request.query_params.get('year')
            if requested_year:
                requested_year = int(requested_year)
            else:
                requested_year = timezone.now().year

            # Berilgan yil uchun barcha oylarni olish
            months = Month.objects.filter(
                branch_id=branch_id,
                year=requested_year
            ).order_by('month')

            if not months.exists():
                return ApiResponse.success(
                    {"detail": f"{requested_year} yil uchun ma'lumotlar topilmadi"},
                    status=status.HTTP_404_NOT_FOUND
                )

            # Natija uchun bo'sh list
            trends = []

            # Qiymatlar uchun listlar (trend va bashorat uchun)
            transport_counts = []
            agreed_amounts = []
            paid_amounts = []
            fuel_amounts = []
            advance_amounts = []
            salary_amounts = []
            other_amounts = []
            driver_earnings = []
            remaining_debts = []
            attendance_days = []

            # Transport turlari bo'yicha statistika
            transport_types = {}

            for month in months:
                # Oylik ma'lumotlarni olish
                transport_count = month.get_transport_count()
                agreed_amount = float(month.get_total_agreed_amount())
                paid_amount = float(month.get_total_paid_amount())
                fuel_amount = float(month.get_total_fuel_amount())
                advance_amount = float(month.get_total_advaced_amount())
                salary_amount = float(month.get_totat_salary())
                other_amount = float(month.get_totat_other())

                # Qo'shimcha statistikalar
                # TransportMonthly obyektlarini olish
                monthly_transports = TransportMonthly.objects.filter(month=month)

                # Haydovchilar daromadi va qolgan qarzlar
                month_driver_earnings = 0
                month_remaining_debt = 0
                month_attendance_days = 0

                # Har bir transportdan ma'lumotlarni yig'ish
                for tm in monthly_transports:
                    attendance_days_count = tm.get_attendance_days()
                    driver_earning = float(tm.agreed_amount) * attendance_days_count

                    month_driver_earnings += driver_earning
                    month_remaining_debt += (driver_earning - float(tm.total_paid))
                    month_attendance_days += attendance_days_count

                # Statistika listlariga qo'shish (trend tahlili uchun)
                transport_counts.append(transport_count)
                agreed_amounts.append(agreed_amount)
                paid_amounts.append(paid_amount)
                fuel_amounts.append(fuel_amount)
                advance_amounts.append(advance_amount)
                salary_amounts.append(salary_amount)
                other_amounts.append(other_amount)
                driver_earnings.append(month_driver_earnings)
                remaining_debts.append(month_remaining_debt)
                attendance_days.append(month_attendance_days)

                # Effektivlik ko'rsatkichlari
                efficiency_rate = month_driver_earnings / (fuel_amount + 0.001) if fuel_amount > 0 else 0
                payment_rate = paid_amount / (month_driver_earnings + 0.001) * 100 if month_driver_earnings > 0 else 0
                daily_rate = month_driver_earnings / (month_attendance_days + 0.001) if month_attendance_days > 0 else 0

                # O'sish ko'rsatkichlari - avvalgi oyga nisbatan o'zgarish
                prev_month_data = trends[-1] if trends else None
                growth_rates = {}

                if prev_month_data:
                    for key in ['transport_count', 'agreed_amount', 'paid_amount', 'fuel_amount', 'driver_earnings']:
                        prev_value = prev_month_data.get(key, 0)
                        current_value = transport_count if key == 'transport_count' else agreed_amount if key == 'agreed_amount' else paid_amount if key == 'paid_amount' else fuel_amount if key == 'fuel_amount' else month_driver_earnings

                        growth = current_value - prev_value
                        growth_percent = (growth / (prev_value + 0.001)) * 100 if prev_value > 0 else 0

                        growth_rates[f"{key}_growth"] = growth
                        growth_rates[f"{key}_growth_percent"] = growth_percent
                else:
                    for key in ['transport_count', 'agreed_amount', 'paid_amount', 'fuel_amount', 'driver_earnings']:
                        growth_rates[f"{key}_growth"] = 0
                        growth_rates[f"{key}_growth_percent"] = 0

                month_data = {
                    "year": month.year,
                    "month": month.month,
                    "month_name": month.get_month_display() if hasattr(month, 'get_month_display') else dict(
                        Month.MONTH_CHOICES).get(month.month),
                    "transport_count": transport_count,
                    "agreed_amount": agreed_amount,
                    "paid_amount": paid_amount,
                    "fuel_amount": fuel_amount,
                    "advance_amount": advance_amount,
                    "salary_amount": salary_amount,
                    "other_amount": other_amount,
                    "driver_earnings": month_driver_earnings,  # Haydovchilar daromadi
                    "remaining_debt": month_remaining_debt,  # Qolgan qarz
                    "attendance_days": month_attendance_days,  # Kelgan kunlar
                    "efficiency_rate": efficiency_rate,  # Effektivlik ko'rsatkichi (daromad/benzin)
                    "payment_rate": payment_rate,  # To'lov ko'rsatkichi (to'langan/daromad)
                    "daily_rate": daily_rate,  # Kunlik o'rtacha daromad
                    **growth_rates  # O'sish ko'rsatkichlari
                }

                # Transport turlari bo'yicha statistika
                month_transport_types = TransportMonthly.objects.filter(
                    month=month
                ).values(
                    'transport__name'
                ).annotate(
                    count=Count('id')
                )

                for item in month_transport_types:
                    transport_type = item['transport__name']
                    if transport_type not in transport_types:
                        transport_types[transport_type] = [0] * len(trends)

                    # Joriy oy uchun qiymatni qo'shish
                    transport_types[transport_type].append(item['count'])

                # Avvalgi oylar uchun 0 qo'shish (agar bu transport turi topilmagan bo'lsa)
                for transport_type in transport_types:
                    if len(transport_types[transport_type]) < len(trends) + 1:
                        transport_types[transport_type].append(0)

                trends.append(month_data)

            # Transport turlari ma'lumotlarini qayta formatlash
            transport_types_data = [
                {
                    "name": transport_type,
                    "data": counts
                }
                for transport_type, counts in transport_types.items()
            ]

            # Bashorat qilish (trend asosida)
            predictions = {}

            # Kelgusi 3 oy uchun bashorat
            if len(trends) >= 3:  # Kamida 3 oy ma'lumotlari mavjud bo'lsa
                # O'rtacha o'sish trendini hisoblash
                def calculate_trend_prediction(data_list, periods=3):
                    if len(data_list) < 3:
                        return [data_list[-1]] * periods

                    # So'nggi 3 oylik ma'lumotlar asosida
                    recent_values = data_list[-3:]

                    # O'rtacha o'sish
                    avg_growth = sum(
                        [recent_values[i] - recent_values[i - 1] for i in range(1, len(recent_values))]) / (
                                         len(recent_values) - 1)

                    # Kelgusi oylar bashorati
                    last_value = recent_values[-1]
                    predictions = []

                    for i in range(periods):
                        next_value = last_value + avg_growth
                        predictions.append(max(0, next_value))  # Manfiy qiymatlarni oldini olish
                        last_value = next_value

                    return predictions

                # Yilning qolgan oylari uchun bashorat (agar 12 oydan kam bo'lsa)
                remaining_months = 12 - len(trends)
                prediction_periods = min(3, remaining_months) if remaining_months > 0 else 3

                # Har bir ko'rsatkich uchun bashorat
                predictions["transport_count"] = calculate_trend_prediction(transport_counts, prediction_periods)
                predictions["agreed_amount"] = calculate_trend_prediction(agreed_amounts, prediction_periods)
                predictions["paid_amount"] = calculate_trend_prediction(paid_amounts, prediction_periods)
                predictions["fuel_amount"] = calculate_trend_prediction(fuel_amounts, prediction_periods)
                predictions["driver_earnings"] = calculate_trend_prediction(driver_earnings, prediction_periods)
                predictions["remaining_debt"] = calculate_trend_prediction(remaining_debts, prediction_periods)

                # O'rtacha ko'rsatkichlar
                predictions["avg_monthly_paid"] = sum(paid_amounts) / len(paid_amounts)
                predictions["avg_monthly_fuel"] = sum(fuel_amounts) / len(fuel_amounts)
                predictions["avg_monthly_earnings"] = sum(driver_earnings) / len(driver_earnings)

                # Keyingi oylar uchun nomlar
                next_months = []
                last_month = months.last().month if months.exists() else 12
                for i in range(1, prediction_periods + 1):
                    next_month_num = (last_month + i) % 12
                    if next_month_num == 0:
                        next_month_num = 12
                    next_month_name = dict(Month.MONTH_CHOICES).get(next_month_num)
                    next_months.append({"month": next_month_num, "month_name": next_month_name})

                predictions["next_months"] = next_months

                # Mavsumiy trendlar (o'xshash oylar uchun taqqoslash)
                current_month = timezone.now().month
                seasonal_trends = {}

                for i, month_data in enumerate(trends):
                    month_num = month_data["month"]
                    if abs(month_num - current_month) == 0 or abs(
                            month_num - current_month) == 12:  # Joriy oy bilan bir xil
                        seasonal_trends["this_month_last_year"] = month_data
                    elif abs(month_num - current_month) == 3 or abs(month_num - current_month) == 9:  # 3 oy farq
                        seasonal_trends["three_months_diff"] = month_data
                    elif abs(month_num - current_month) == 6:  # 6 oy farq
                        seasonal_trends["six_months_diff"] = month_data

                predictions["seasonal_trends"] = seasonal_trends

            # Natija
            result = {
                "months": trends,
                "transport_types": transport_types_data,
                "predictions": predictions,
                "trends_analysis": {
                    "transport_count_trend": "increasing" if len(transport_counts) > 1 and transport_counts[-1] >
                                                             transport_counts[0] else "decreasing" if len(
                        transport_counts) > 1 and transport_counts[-1] < transport_counts[0] else "stable",
                    "paid_amount_trend": "increasing" if len(paid_amounts) > 1 and paid_amounts[-1] > paid_amounts[
                        0] else "decreasing" if len(paid_amounts) > 1 and paid_amounts[-1] < paid_amounts[
                        0] else "stable",
                    "fuel_amount_trend": "increasing" if len(fuel_amounts) > 1 and fuel_amounts[-1] > fuel_amounts[
                        0] else "decreasing" if len(fuel_amounts) > 1 and fuel_amounts[-1] < fuel_amounts[
                        0] else "stable",
                    "earnings_trend": "increasing" if len(driver_earnings) > 1 and driver_earnings[-1] >
                                                      driver_earnings[0] else "decreasing" if len(
                        driver_earnings) > 1 and driver_earnings[-1] < driver_earnings[0] else "stable",
                    "debt_trend": "increasing" if len(remaining_debts) > 1 and remaining_debts[-1] > remaining_debts[
                        0] else "decreasing" if len(remaining_debts) > 1 and remaining_debts[-1] < remaining_debts[
                        0] else "stable",
                }
            }

            # Yillik statistikalar qo'shish
            if trends:
                # Jami yillik statistikalar
                yearly_stats = {
                    "year": requested_year,
                    "total_transport_count": max(transport_counts) if transport_counts else 0,
                    "total_agreed_amount": sum(agreed_amounts),
                    "total_paid_amount": sum(paid_amounts),
                    "total_fuel_amount": sum(fuel_amounts),
                    "total_advance_amount": sum(advance_amounts),
                    "total_salary_amount": sum(salary_amounts),
                    "total_other_amount": sum(other_amounts),
                    "total_driver_earnings": sum(driver_earnings),
                    "total_remaining_debt": sum(remaining_debts),
                    "total_attendance_days": sum(attendance_days),
                    "avg_monthly_transport_count": sum(transport_counts) / len(
                        transport_counts) if transport_counts else 0,
                    "avg_monthly_paid_amount": sum(paid_amounts) / len(paid_amounts) if paid_amounts else 0,
                    "avg_monthly_fuel_amount": sum(fuel_amounts) / len(fuel_amounts) if fuel_amounts else 0,
                    "avg_monthly_driver_earnings": sum(driver_earnings) / len(
                        driver_earnings) if driver_earnings else 0,
                    "yearly_efficiency_rate": sum(driver_earnings) / (sum(fuel_amounts) + 0.001) if sum(
                        fuel_amounts) > 0 else 0,
                    "yearly_payment_rate": (sum(paid_amounts) / (sum(driver_earnings) + 0.001)) * 100 if sum(
                        driver_earnings) > 0 else 0,
                    "monthly_coverage": len(trends),  # Nechta oy ma'lumotlari mavjud
                }
                result["yearly_stats"] = yearly_stats

                # Transport turlari bo'yicha yillik statistika
                yearly_transport_types = {}
                for transport_type, counts in transport_types.items():
                    yearly_transport_types[transport_type] = sum(counts)

                result["yearly_transport_types"] = [
                    {"name": name, "count": count}
                    for name, count in yearly_transport_types.items()
                ]

                # Oylar orasidagi farqlar (1-oy va oxirgi oy)
                if len(trends) > 1:
                    first_month = trends[0]
                    last_month = trends[-1]

                    month_differences = {
                        "transport_count_diff": last_month["transport_count"] - first_month["transport_count"],
                        "paid_amount_diff": last_month["paid_amount"] - first_month["paid_amount"],
                        "fuel_amount_diff": last_month["fuel_amount"] - first_month["fuel_amount"],
                        "driver_earnings_diff": last_month["driver_earnings"] - first_month["driver_earnings"],
                        "remaining_debt_diff": last_month["remaining_debt"] - first_month["remaining_debt"],
                    }

                    result["month_differences"] = month_differences

                # Oylik o'rtacha o'sish
                if len(trends) > 1:
                    monthly_growth_rates = {
                        "transport_count_growth": (transport_counts[-1] - transport_counts[0]) / len(transport_counts),
                        "paid_amount_growth": (paid_amounts[-1] - paid_amounts[0]) / len(paid_amounts),
                        "fuel_amount_growth": (fuel_amounts[-1] - fuel_amounts[0]) / len(fuel_amounts),
                        "driver_earnings_growth": (driver_earnings[-1] - driver_earnings[0]) / len(driver_earnings),
                        "remaining_debt_growth": (remaining_debts[-1] - remaining_debts[0]) / len(remaining_debts),
                    }

                    result["monthly_growth_rates"] = monthly_growth_rates

            return ApiResponse.success(result)

        except Exception as e:
            return ApiResponse.error(str(e))
