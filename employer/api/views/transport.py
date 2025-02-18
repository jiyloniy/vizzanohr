from datetime import datetime

from django.db import transaction
from django.db.models import Count, Q, Sum
from rest_framework.views import APIView

from authenticate.roles import TransportRole
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.transport import (
    TransportSerializer,
    TransportAttendanceSerializer,
    TransportSalarySerializer
)
from employer.models.Transport import Transport, TransportAttendance, TransportSalary


class BaseEmployeeView(APIView):
    permission_classes = [TransportRole]
    authentication_classes = [PHPJWTAuthentication]

    def get_queryset(self, branch_id, *args, **kwargs):
        return Transport.objects.filter(branch_id=branch_id, is_active=True)


class TransportView(BaseEmployeeView):
    def get(self, request, transport_id=None):
        try:
            branch_id = request.branch_id

            if transport_id:
                # Asosiy filter
                filters = {
                    'id': transport_id,
                    'branch_id': branch_id
                }

                transport = Transport.objects.filter(**filters).first()
                if not transport:
                    return ApiResponse.error("Transport topilmadi")

                # Transport asosiy ma'lumotlari
                transport_data = TransportSerializer(transport).data

                # Vaqt bo'yicha filterlar
                date_from = request.GET.get('date_from')
                date_to = request.GET.get('date_to')
                month = request.GET.get('month')  # Format: 2024-02
                year = request.GET.get('year')

                attendance_filters = {'transport': transport}
                salary_filters = {'transport': transport}

                if date_from and date_to:
                    date_range = [date_from, date_to]
                    attendance_filters['date__range'] = date_range
                    salary_filters['date__range'] = date_range
                elif month:
                    date_obj = datetime.strptime(month, '%Y-%m')
                    attendance_filters['date__month'] = date_obj.month
                    attendance_filters['date__year'] = date_obj.year
                    salary_filters['date__month'] = date_obj.month
                    salary_filters['date__year'] = date_obj.year
                elif year:
                    attendance_filters['date__year'] = year
                    salary_filters['date__year'] = year

                # Status filterlari
                is_checked = request.GET.get('is_checked')
                if is_checked is not None:
                    attendance_filters['is_checked'] = is_checked == 'true'

                is_paid = request.GET.get('is_paid')
                if is_paid is not None:
                    salary_filters['is_paid'] = is_paid == 'true'

                # Vaqt oralig'i filterlari (kun ichida)
                time_from = request.GET.get('time_from')  # Format: 09:00:00
                time_to = request.GET.get('time_to')  # Format: 18:00:00

                if time_from:
                    attendance_filters['date__time__gte'] = time_from
                if time_to:
                    attendance_filters['date__time__lte'] = time_to

                # Limit filterlar
                days_limit = int(request.GET.get('days_limit', 30))  # Default: 30 kun
                salary_months = int(request.GET.get('salary_months', 12))  # Default: 12 oy

                # Davomatlar
                attendances = TransportAttendance.objects.filter(
                    **attendance_filters
                ).order_by('-date')

                if not any([date_from, date_to, month, year]):
                    attendances = attendances[:days_limit]

                # Davomatlar statistikasi
                attendance_stats = {
                    'total_days': attendances.count(),
                    'present_days': attendances.filter(is_checked=True).count(),
                    'absent_days': attendances.filter(is_checked=False).count(),
                    'attendance_by_day': []
                }

                # Kunlik davomatlar
                for attendance in attendances:
                    attendance_stats['attendance_by_day'].append({
                        'date': attendance.date.strftime('%Y-%m-%d'),
                        'time': attendance.date.strftime('%H:%M:%S'),
                        'is_checked': attendance.is_checked,
                        'checked_by': attendance.checked_by.name if attendance.checked_by else None,
                    })

                # Performance statistikasi
                if attendance_stats['total_days'] > 0:
                    attendance_stats['performance'] = {
                        'attendance_percentage': round(
                            attendance_stats['present_days'] / attendance_stats['total_days'] * 100, 2
                        ),
                        'on_time_count': attendances.filter(
                            is_checked=True,
                            date__time__lte=datetime.strptime('09:00:00', '%H:%M:%S').time()
                        ).count(),
                        'late_count': attendances.filter(
                            is_checked=True,
                            date__time__gt=datetime.strptime('09:00:00', '%H:%M:%S').time()
                        ).count()
                    }
                    if attendance_stats['present_days'] > 0:
                        attendance_stats['performance']['on_time_percentage'] = round(
                            attendance_stats['performance']['on_time_count'] / attendance_stats['present_days'] * 100, 2
                        )

                # Oyliklar
                salaries = TransportSalary.objects.filter(**salary_filters).order_by('-date')
                if not any([date_from, date_to, month, year]):
                    salaries = salaries[:salary_months]

                # Oyliklar statistikasi
                salary_stats = {
                    'base_salary': float(transport.salary),
                    'total': {
                        'total': float(salaries.aggregate(Sum('salary'))['salary__sum'] or 0),
                        'paid': float(salaries.filter(is_paid=True).aggregate(Sum('salary'))['salary__sum'] or 0),
                        'unpaid': float(salaries.filter(is_paid=False).aggregate(Sum('salary'))['salary__sum'] or 0)
                    },
                    'salary_by_month': []
                }

                # Oylar bo'yicha statistika
                months_data = salaries.dates('date', 'month')
                for month in months_data:
                    month_salaries = salaries.filter(date__month=month.month, date__year=month.year)
                    month_attendances = attendances.filter(date__month=month.month, date__year=month.year)

                    salary_stats['salary_by_month'].append({
                        'month': month.strftime('%Y-%m'),
                        'total': float(month_salaries.aggregate(Sum('salary'))['salary__sum'] or 0),
                        'paid': float(month_salaries.filter(is_paid=True).aggregate(Sum('salary'))['salary__sum'] or 0),
                        'unpaid': float(
                            month_salaries.filter(is_paid=False).aggregate(Sum('salary'))['salary__sum'] or 0),
                        'working_days': month_attendances.filter(is_checked=True).count(),
                        'total_days': month_attendances.count()
                    })

                response_data = {
                    'transport': transport_data,
                    'attendance': attendance_stats,
                    'salary': salary_stats
                }

                return ApiResponse.success(data=response_data)

            # Agar ID kelmagan bo'lsa, transportlar ro'yxati
            else:
                filters = {'branch_id': branch_id}

                transports = Transport.objects.filter(**filters)
                data = TransportSerializer(transports, many=True).data
                return ApiResponse.success(data=data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id  # branch_id emas, branch maydoniga o'zgartiramiz

            serializer = TransportSerializer(data=data)
            if not serializer.is_valid():
                return ApiResponse.error(serializer.errors)

            serializer.save()
            return ApiResponse.success(data=serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    def patch(self, request, transport_id):
        try:
            branch_id = request.branch_id

            if not transport_id:
                return ApiResponse.error("Transport ID kerak")

            transport = Transport.objects.filter(
                id=transport_id,
                branch_id=branch_id
            ).first()

            if not transport:
                return ApiResponse.error("Transport topilmadi")

            serializer = TransportSerializer(
                transport,
                data=request.data,
                partial=True
            )

            if not serializer.is_valid():
                return ApiResponse.error(serializer.errors)

            serializer.save()
            return ApiResponse.success(data=serializer.data)

        except Exception as e:
            return ApiResponse.error(str(e))


class TransportAttendanceView(BaseEmployeeView):
    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            checked_by = request.user.employee.id
            attendances_data = request.data

            if not isinstance(attendances_data, list):
                return ApiResponse.error("Ma'lumotlar list ko'rinishida bo'lishi kerak")

            created_attendances = []
            errors = []

            for data in attendances_data:
                try:
                    # Transport tekshirish
                    transport = Transport.objects.filter(
                        id=data.get('transport'),
                        branch_id=branch_id,
                        is_active=True
                    ).first()

                    if not transport:
                        errors.append(f"Transport topilmadi: {data.get('transport')}")
                        continue

                    # Davomat ma'lumotlarini tayyorlash
                    attendance_data = {
                        'transport': transport.id,
                        'checked_by': checked_by,
                        'is_checked': data.get('is_checked', False),
                        'date': data.get('date')
                    }

                    # Bir kunga bir marta davomat qo'yish tekshiruvi
                    existing_attendance = TransportAttendance.objects.filter(
                        transport_id=transport.id,
                        date__date=datetime.strptime(data.get('date'), '%Y-%m-%d').date()
                    ).first()

                    if existing_attendance:
                        errors.append(f"Bu kunga davomat mavjud: Transport {transport.id}, Sana {data.get('date')}")
                        continue

                    attendance_serializer = TransportAttendanceSerializer(data=attendance_data)
                    if attendance_serializer.is_valid():
                        attendance = attendance_serializer.save()
                        created_attendances.append(attendance)

                        # Agar kelgan bo'lsa (is_checked=True), oylikni hisoblash
                        if attendance.is_checked:
                            salary_data = {
                                'transport': transport.id,
                                'salary': transport.salary,
                                'date': attendance.date,
                                'is_paid': False
                            }
                            salary_serializer = TransportSalarySerializer(data=salary_data)
                            if salary_serializer.is_valid():
                                salary_serializer.save()
                    else:
                        errors.append(f"Validatsiya xatosi: {attendance_serializer.errors}")

                except Exception as e:
                    errors.append(f"Xatolik yuz berdi: {str(e)}")

            response_data = {
                'created': TransportAttendanceSerializer(created_attendances, many=True).data,
                'total_created': len(created_attendances)
            }

            if errors:
                response_data['errors'] = errors

            if not created_attendances:
                return ApiResponse.error(f"Hech qanday davomat qo'shilmadi:{errors}")

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request):
        try:
            branch_id = request.branch_id
            checked_by = request.user.employee.id
            attendances_data = request.data

            if not isinstance(attendances_data, list):
                return ApiResponse.error("Ma'lumotlar list ko'rinishida bo'lishi kerak")

            updated_attendances = []
            errors = []

            for data in attendances_data:
                try:
                    transport_id = data.get('transport')
                    date = data.get('date')

                    if not transport_id or not date:
                        errors.append("Transport ID va sana talab qilinadi")
                        continue

                    # Davomatni transport va sana bo'yicha izlash
                    attendance = TransportAttendance.objects.filter(
                        transport_id=transport_id,
                        transport__branch_id=branch_id,
                        date__date=datetime.strptime(date, '%Y-%m-%d').date()
                    ).first()

                    if not attendance:
                        errors.append(f"Davomat topilmadi: Transport {transport_id}, Sana {date}")
                        continue

                    old_is_checked = attendance.is_checked

                    # Update data
                    update_data = {
                        'is_checked': data.get('is_checked', old_is_checked),
                        'checked_by': checked_by
                    }

                    serializer = TransportAttendanceSerializer(
                        attendance,
                        data=update_data,
                        partial=True
                    )

                    if not serializer.is_valid():
                        errors.append(f"Validatsiya xatosi: {serializer.errors}")
                        continue

                    attendance = serializer.save()
                    updated_attendances.append(attendance)

                    # Status o'zgarishiga qarab oylikni yangilash
                    if old_is_checked != attendance.is_checked:
                        if attendance.is_checked:
                            # Kelgan deb belgilangan - oylik qo'shish
                            salary_data = {
                                'transport': attendance.transport.id,
                                'salary': attendance.transport.salary,
                                'date': attendance.date,
                                'is_paid': False
                            }
                            salary_serializer = TransportSalarySerializer(data=salary_data)
                            if salary_serializer.is_valid():
                                salary_serializer.save()
                        else:
                            # Kelmagan deb belgilangan - oylikni o'chirish
                            TransportSalary.objects.filter(
                                transport=attendance.transport,
                                date__date=attendance.date.date()
                            ).delete()

                except Exception as e:
                    errors.append(f"Xatolik yuz berdi: {str(e)}")

            response_data = {
                'updated': TransportAttendanceSerializer(updated_attendances, many=True).data,
                'total_updated': len(updated_attendances)
            }

            if errors:
                response_data['errors'] = errors

            if not updated_attendances:
                return ApiResponse.error("Hech qanday davomat yangilanmadi", errors=errors)

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def get(self, request):
        try:
            branch_id = request.branch_id
            filters = {
                'transport__branch_id': branch_id,
                'transport__is_active': True
            }

            # === VAQT BO'YICHA FILTERLAR ===
            day = request.GET.get('day')
            week = request.GET.get('week')
            month = request.GET.get('month')
            quarter = request.GET.get('quarter')
            year = request.GET.get('year', datetime.now().year)

            if day:
                date_obj = datetime.strptime(day, '%Y-%m-%d')
                filters['date__date'] = date_obj.date()
            elif week:
                filters['date__week'] = week
                filters['date__year'] = year
            elif month:
                filters['date__month'] = month
                filters['date__year'] = year
            elif quarter:
                filters['date__quarter'] = quarter
                filters['date__year'] = year
            elif year:
                filters['date__year'] = year

            # Transport filteri
            transport_id = request.GET.get('transport_id')
            if transport_id:
                filters['transport_id'] = transport_id

            # Status filteri
            is_checked = request.GET.get('is_checked')
            if is_checked is not None:
                filters['is_checked'] = is_checked == 'true'

            # Saralash
            order_by = request.GET.get('order_by', '-date')

            queryset = TransportAttendance.objects.filter(**filters).order_by(order_by)

            # Statistika
            stats = self._calculate_stats(queryset, filters.get('date__date'))

            response_data = {
                'items': TransportAttendanceSerializer(queryset, many=True).data,
                'total_count': queryset.count(),
                'stats': stats
            }

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def _calculate_stats(self, queryset, specific_date=None):
        stats = {
            'attendance': {
                'total_count': queryset.count(),
                'checked_count': queryset.filter(is_checked=True).count(),
                'unchecked_count': queryset.filter(is_checked=False).count(),
            }
        }

        if specific_date:
            stats['attendance'].update({
                'on_time_count': queryset.filter(
                    date__time__lte=datetime.strptime('09:00:00', '%H:%M:%S').time()
                ).count(),
                'late_count': queryset.filter(
                    date__time__gt=datetime.strptime('09:00:00', '%H:%M:%S').time()
                ).count(),
            })

        # Transport bo'yicha statistika
        stats['by_transport'] = queryset.values(
            'transport__name'
        ).annotate(
            total=Count('id'),
            checked=Count('id', filter=Q(is_checked=True)),
            unchecked=Count('id', filter=Q(is_checked=False))
        )

        # Oylik statistikasi
        stats['salary'] = {
            'total': TransportSalary.objects.filter(
                transport__in=queryset.values('transport_id'),
                date__date__in=queryset.values('date__date')
            ).aggregate(
                total=Sum('salary'),
                paid=Sum('salary', filter=Q(is_paid=True)),
                unpaid=Sum('salary', filter=Q(is_paid=False))
            )
        }

        return stats


class TransportSalaryView(BaseEmployeeView):
    def get(self, request):
        try:
            branch_id = request.branch_id
            filters = {
                'transport__branch_id': branch_id,
                'transport__is_active': True
            }

            # Vaqt filterlari
            period = request.GET.get('period', 'all')  # all, day, month, year
            date = request.GET.get('date')

            if period == 'day' and date:
                filters['date__date'] = datetime.strptime(date, '%Y-%m-%d').date()
            elif period == 'month' and date:
                date_obj = datetime.strptime(date, '%Y-%m')
                filters['date__month'] = date_obj.month
                filters['date__year'] = date_obj.year
            elif period == 'year' and date:
                filters['date__year'] = date

            # To'lov status filterlari
            is_paid = request.GET.get('is_paid')
            if is_paid is not None:
                filters['is_paid'] = is_paid == 'true'

            # Transport filteri
            transport_id = request.GET.get('transport_id')
            if transport_id:
                filters['transport_id'] = transport_id

            queryset = TransportSalary.objects.filter(**filters)

            response_data = {
                'items': TransportSalarySerializer(queryset, many=True).data,
                'total_count': queryset.count(),
                'total_sum': queryset.aggregate(total=Sum('salary'))['total'] or 0,
                'paid_sum': queryset.filter(is_paid=True).aggregate(
                    total=Sum('salary'))['total'] or 0,
                'unpaid_sum': queryset.filter(is_paid=False).aggregate(
                    total=Sum('salary'))['total'] or 0
            }

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))
