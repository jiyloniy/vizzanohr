from datetime import datetime

from django.db import transaction, models
from django.db.models import Sum, Count, F
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import TransportRole
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.transport import MonthSerializer, TransportMonthlySerializer, \
    TransportAttendanceSerializer, TransportSerializer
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
            if year:
                # oylar ro'yxati
                month_list = Month.objects.filter(branch_id=branch_id, year=year).order_by('month').all()
                data = {
                    "months": [
                        {'id': month.id,
                         'month_name': month.get_month_display(),
                         "month_number": month.month,
                         'is_closed': month.is_closed,
                         'total_agreed_amount': month.get_total_agreed_amount(),
                         'total_paid_amount': month.get_total_paid_amount(),
                         'total_fuel_amount': month.get_total_fuel_amount(),
                         'total_paid_advaced_amount': month.get_total_advaced_amount(),
                         'total_paid_salry': month.get_totat_salary(),
                         'total_paid_other': month.get_totat_other(),
                         'related_transport': [
                             {
                                 'transport_monthly': transport.id,
                                 'transport_id': transport.transport_id,
                                 'transport_model': transport.transport.name,
                                 'transport_code':transport.transport.state_number,
                                 'driver_name': transport.transport.driver_name,
                                 'agreed_amount': transport.agreed_amount,
                                 'total_paid': transport.total_paid,
                                 'is_active': transport.is_active,
                                 'total_fuel': transport.total_fuel,
                                 'total_attandance': transport.get_attendance_days(),
                                 'remain': transport.get_remaining_amount(),
                                 'attandance': {
                                     'days': [
                                         {
                                             "attendance_id": day.id,
                                             'date': day.date,
                                             'is_present': day.is_present,
                                             'fuel_amount': day.fuel_amount,
                                             'checked_by': day.checked_by.name,
                                         } for day in
                                         TransportAttendance.objects.filter(transport_monthly=transport).all()
                                     ],
                                     'some_calculations': {
                                         'attendance_count': TransportAttendance.objects.filter(
                                             transport_monthly=transport).all().count(),
                                         'total_earned': int(TransportAttendance.objects.filter(
                                             transport_monthly=transport).all().count()) * transport.agreed_amount,
                                         'total_advance': TransportPayment.objects.filter(
                                             transport_monthly=transport, payment_type='ADVANCE'
                                         ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0,

                                         'total_payed': TransportPayment.objects.filter(
                                             transport_monthly=transport, payment_type='SALARY'
                                         ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0,

                                         'other': TransportPayment.objects.filter(
                                             transport_monthly=transport, payment_type='OTHER'
                                         ).aggregate(total_amount=Sum('amount'))['total_amount'] or 0,
                                         'total_remaing': (int(TransportAttendance.objects.filter(
                                             transport_monthly=transport).all().count()) * transport.agreed_amount) - (
                                                                  (TransportPayment.objects.filter(
                                                                      transport_monthly=transport,
                                                                      payment_type='ADVANCE'
                                                                  ).aggregate(total_amount=Sum('amount'))[
                                                                       'total_amount'] or 0) +

                                                                  (TransportPayment.objects.filter(
                                                                      transport_monthly=transport, payment_type='SALARY'
                                                                  ).aggregate(total_amount=Sum('amount'))[
                                                                       'total_amount'] or 0) +

                                                                  (TransportPayment.objects.filter(
                                                                      transport_monthly=transport, payment_type='OTHER'
                                                                  ).aggregate(total_amount=Sum('amount'))[
                                                                       'total_amount'] or 0)
                                                          ),

                                     }

                                 },
                             } for transport in month.transport_monthly.all().order_by('-created_at')
                         ]
                         } for month in month_list
                    ]
                }
                print(data)
                return ApiResponse.success(data)
            else:
                return ApiResponse.error('year required')
        except Exception as e:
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
                    total_paid=Sum('transportpayment__amount', default=0),
                    total_fuel=Sum('transportattendance__fuel_amount',
                                   filter=models.Q(transportattendance__is_present=True), default=0),
                    attendance_count=Count('transportattendance',
                                           filter=models.Q(transportattendance__is_present=True)),
                    remaining_amount=F('agreed_amount') - Sum('transportpayment__amount', default=0)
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
                    advance_sum = payments.filter(payment_type='ADVANCE').aggregate(sum=Sum('amount'))['sum'] or 0
                    salary_sum = payments.filter(payment_type='SALARY').aggregate(sum=Sum('amount'))['sum'] or 0
                    other_sum = payments.filter(payment_type='OTHER').aggregate(sum=Sum('amount'))['sum'] or 0

                    # Davomat statistikasi
                    present_days = attendances.filter(is_present=True).count()
                    absent_days = attendances.filter(is_present=False).count()
                    total_fuel = attendances.aggregate(sum=Sum('fuel_amount'))['sum'] or 0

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
                            'total_earned': present_days * tm.agreed_amount,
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
