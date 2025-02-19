from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone
from django.utils.timezone import make_aware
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
                transport = Transport.objects.filter(id=transport_id).first()
                if not transport:
                    return ApiResponse.error("Transport topilmadi")

                transport_data = TransportSerializer(transport).data

                # Get all filter parameters
                date_from = request.GET.get('date_from')
                date_to = request.GET.get('date_to')
                month = request.GET.get('month')
                year = request.GET.get('year')
                days_limit = int(request.GET.get('days_limit', 30))
                salary_months = int(request.GET.get('salary_months', 12))

                # Base attendance query
                attendance_query = TransportAttendance.objects.filter(transport=transport)

                # Apply date filters if any exist
                if date_from and date_to:
                    attendance_query = attendance_query.filter(date__range=[date_from, date_to])
                elif month:
                    date_obj = datetime.strptime(month, '%Y-%m')
                    attendance_query = attendance_query.filter(
                        date__month=date_obj.month,
                        date__year=date_obj.year
                    )
                elif year:
                    attendance_query = attendance_query.filter(date__year=year)

                # Apply status and time filters
                is_checked = request.GET.get('is_checked')
                if is_checked is not None:
                    attendance_query = attendance_query.filter(is_checked=is_checked == 'true')

                time_from = request.GET.get('time_from')
                time_to = request.GET.get('time_to')
                if time_from:
                    attendance_query = attendance_query.filter(date__time__gte=time_from)
                if time_to:
                    attendance_query = attendance_query.filter(date__time__lte=time_to)

                # Order the query
                attendance_query = attendance_query.order_by('-date')

                # Get total count before slicing
                total_attendances = attendance_query.count()

                # Apply limit only if no date filters
                if not any([date_from, date_to, month, year]):
                    attendances = list(attendance_query[:days_limit])
                else:
                    attendances = list(attendance_query)

                # Calculate attendance stats
                present_days = sum(1 for a in attendances if a.is_checked)
                absent_days = len(attendances) - present_days

                attendance_stats = {
                    'total_days': len(attendances),
                    'present_days': present_days,
                    'absent_days': absent_days,
                    'attendance_by_day': []
                }

                # Prepare daily attendance data
                for attendance in attendances:
                    attendance_stats['attendance_by_day'].append({
                        'date': attendance.date.strftime('%Y-%m-%d'),
                        'time': attendance.date.strftime('%H:%M:%S'),
                        'is_checked': attendance.is_checked,
                        'checked_by': attendance.checked_by.name if attendance.checked_by else None,
                    })

                # Calculate performance stats
                if attendance_stats['total_days'] > 0:
                    on_time_threshold = datetime.strptime('09:00:00', '%H:%M:%S').time()
                    on_time_count = sum(1 for a in attendances
                                        if a.is_checked and a.date.time() <= on_time_threshold)
                    late_count = sum(1 for a in attendances
                                     if a.is_checked and a.date.time() > on_time_threshold)

                    attendance_stats['performance'] = {
                        'attendance_percentage': round(
                            present_days / len(attendances) * 100, 2
                        ),
                        'on_time_count': on_time_count,
                        'late_count': late_count
                    }

                    if present_days > 0:
                        attendance_stats['performance']['on_time_percentage'] = round(
                            on_time_count / present_days * 100, 2
                        )

                # Base salary query
                salary_query = TransportSalary.objects.filter(transport=transport)

                # Apply date filters to salary query
                if date_from and date_to:
                    salary_query = salary_query.filter(date__range=[date_from, date_to])
                elif month:
                    date_obj = datetime.strptime(month, '%Y-%m')
                    salary_query = salary_query.filter(
                        date__month=date_obj.month,
                        date__year=date_obj.year
                    )
                elif year:
                    salary_query = salary_query.filter(date__year=year)

                # Apply paid status filter
                is_paid = request.GET.get('is_paid')
                if is_paid is not None:
                    salary_query = salary_query.filter(is_paid=is_paid == 'true')

                # Order salaries
                salary_query = salary_query.order_by('-date')

                # Get complete salary queryset
                if not any([date_from, date_to, month, year]):
                    salaries = list(salary_query[:salary_months])
                else:
                    salaries = list(salary_query)

                # Calculate salary totals
                total_salary = sum(s.salary for s in salaries)
                paid_salary = sum(s.salary for s in salaries if s.is_paid)
                unpaid_salary = sum(s.salary for s in salaries if not s.is_paid)

                salary_stats = {
                    'base_salary': float(transport.salary),
                    'total': {
                        'total': float(total_salary),
                        'paid': float(paid_salary),
                        'unpaid': float(unpaid_salary)
                    },
                    'salary_by_month': []
                }

                # Group by month for salary statistics
                month_groups = {}
                for salary in salaries:
                    month_key = salary.date.strftime('%Y-%m')
                    if month_key not in month_groups:
                        month_groups[month_key] = {
                            'salaries': [],
                            'attendances': []
                        }
                    month_groups[month_key]['salaries'].append(salary)

                for attendance in attendances:
                    month_key = attendance.date.strftime('%Y-%m')
                    if month_key in month_groups:
                        month_groups[month_key]['attendances'].append(attendance)

                # Calculate monthly statistics
                for month_key, data in month_groups.items():
                    month_salaries = data['salaries']
                    month_attendances = data['attendances']

                    month_total = sum(s.salary for s in month_salaries)
                    month_paid = sum(s.salary for s in month_salaries if s.is_paid)
                    month_unpaid = sum(s.salary for s in month_salaries if not s.is_paid)

                    salary_stats['salary_by_month'].append({
                        'month': month_key,
                        'total': float(month_total),
                        'paid': float(month_paid),
                        'unpaid': float(month_unpaid),
                        'working_days': sum(1 for a in month_attendances if a.is_checked),
                        'total_days': len(month_attendances)
                    })

                # Sort salary_by_month by date (newest first)
                salary_stats['salary_by_month'].sort(key=lambda x: x['month'], reverse=True)

                return ApiResponse.success(data={
                    'transport': transport_data,
                    'attendance': attendance_stats,
                    'salary': salary_stats
                })

            else:
                transports = Transport.objects.filter(branch_id=branch_id)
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

                    # Sanani to'g'ri formatda olish
                    date_str = data.get('date')
                    try:
                        # Sanani split qilib olish
                        year, month, day = date_str.split('-')
                        year, month, day = int(year), int(month), int(day)

                        # Kunning boshlanishi va oxirini hisoblash
                        day_start = timezone.make_aware(datetime(year, month, day, 0, 0, 0))
                        day_end = timezone.make_aware(datetime(year, month, day, 23, 59, 59))

                        # Joriy vaqt bilan davomat qo'shish uchun
                        current_time = timezone.now().time()
                        date_obj = timezone.make_aware(
                            datetime.combine(datetime(year, month, day).date(), current_time))

                    except ValueError:
                        errors.append(f"Sana formati noto'g'ri: {date_str}. Format: YYYY-MM-DD bo'lishi kerak")
                        continue

                    # Bir kunga bir marta davomat qo'yish tekshiruvi
                    existing_attendance = TransportAttendance.objects.filter(
                        transport_id=transport.id,
                        date__range=(day_start, day_end)
                    ).exists()

                    if existing_attendance:
                        errors.append(f"Bu kunga davomat mavjud: Transport {transport.id}, Sana {date_str}")
                        continue

                    # Davomat ma'lumotlarini tayyorlash
                    attendance_data = {
                        'transport': transport.id,
                        'checked_by': checked_by,
                        'is_checked': data.get('is_checked', False),
                        'date': date_obj
                    }

                    attendance_serializer = TransportAttendanceSerializer(data=attendance_data)
                    if attendance_serializer.is_valid():
                        attendance = attendance_serializer.save()
                        created_attendances.append(attendance)

                        # Agar kelgan bo'lsa (is_checked=True), oylikni hisoblash
                        if attendance.is_checked:
                            salary_data = {
                                'transport': transport.id,
                                'salary': transport.salary,
                                'date': date_obj,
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
                return ApiResponse.error(f"Hech qanday davomat qo'shilmadi: {errors}")

            return ApiResponse.success(data=response_data, status=201)

        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request):
        try:
            # Request data validatsiyasi
            attendances_data = request.data
            if not isinstance(attendances_data, list):
                attendances_data = [attendances_data]

            updated_attendances = []
            errors = []

            for data in attendances_data:
                try:
                    # Asosiy maydonlarni olish
                    transport_id = data.get('transport')
                    date_str = data.get('date')
                    is_checked = data.get('is_checked', False)

                    # Asosiy maydonlar validatsiyasi
                    if not transport_id or not date_str:
                        errors.append({
                            "error": "Majburiy maydonlar to'ldirilmagan",
                            "fields": ["transport", "date"]
                        })
                        continue

                    # Sanani split qilib olish
                    try:
                        year, month, day = date_str.split('-')
                        year, month, day = int(year), int(month), int(day)

                        # Kunning boshlanishi va oxirini hisoblash
                        day_start = make_aware(datetime.combine(datetime(year, month, day), datetime.min.time()))
                        day_end = make_aware(datetime.combine(datetime(year, month, day), datetime.max.time()))
                        print(day_start, day_end)
                    except ValueError:
                        errors.append({
                            "error": "Sana formati noto'g'ri. Format: YYYY-MM-DD bo'lishi kerak",
                            "date": date_str
                        })
                        continue

                    # Davomatni qidirish
                    print(f"Searching attendance for transport {transport_id} between {day_start} and {day_end}")
                    attendance = TransportAttendance.objects.filter(
                        transport_id=transport_id,
                        date__range=(day_start, day_end)
                    ).first()

                    if not attendance:
                        # Agar topilmasa, xatolik qo'shamiz
                        errors.append({
                            "error": "Davomat topilmadi",
                            "transport": transport_id,
                            "date": date_str
                        })
                        continue

                    # Eski holatni saqlab olamiz
                    old_is_checked = attendance.is_checked

                    # Ma'lumotlarni yangilash
                    attendance.is_checked = is_checked
                    attendance.checked_by = request.user.employee
                    attendance.save()

                    # Oylik bilan ishlash
                    if old_is_checked != is_checked:
                        if is_checked:
                            # Kelgan deb belgilansa - oylik qo'shish
                            TransportSalary.objects.create(
                                transport_id=transport_id,
                                salary=attendance.transport.salary,
                                date=attendance.date,
                                is_paid=False
                            )
                        else:
                            # Kelmagan deb belgilansa - oylikni o'chirish
                            TransportSalary.objects.filter(
                                transport_id=transport_id,
                                date__range=(day_start, day_end)
                            ).delete()

                    updated_attendances.append(attendance)

                except Exception as e:
                    errors.append({
                        "error": str(e),
                        "data": data
                    })

            # Response data tayyorlash
            response_data = {
                "updated_count": len(updated_attendances),
                "updated": TransportAttendanceSerializer(updated_attendances, many=True).data
            }

            if errors:
                response_data["errors"] = errors

            if not updated_attendances:
                data = {"errors": errors}
                return ApiResponse.error(
                    message=f"Hech qanday davomat yangilanmadi {data}",

                )

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(message=str(e))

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
            year = request.GET.get('year')

            if day:
                try:
                    year, month, day = day.split('-')
                    year, month, day = int(year), int(month), int(day)

                    # Kunning boshlanishi va oxirini hisoblash
                    day_start = timezone.make_aware(datetime(year, month, day, 0, 0, 0))
                    day_end = timezone.make_aware(datetime(year, month, day, 23, 59, 59))

                    filters['date__range'] = (day_start, day_end)

                except ValueError:
                    return ApiResponse.error("Sana formati noto'g'ri. Format: YYYY-MM-DD bo'lishi kerak")
            elif week and year:
                try:
                    year_int = int(year)
                    week_int = int(week)
                    filters['date__year'] = year_int
                    filters['date__week'] = week_int
                except ValueError:
                    return ApiResponse.error("Hafta yoki yil raqami noto'g'ri formatda")
            elif month and year:
                try:
                    year_int = int(year)
                    month_int = int(month)
                    # Oyning birinchi va oxirgi kunini hisoblash
                    first_day = timezone.make_aware(datetime(year_int, month_int, 1))
                    if month_int == 12:
                        last_day = timezone.make_aware(datetime(year_int + 1, 1, 1)) - timedelta(seconds=1)
                    else:
                        last_day = timezone.make_aware(datetime(year_int, month_int + 1, 1)) - timedelta(seconds=1)

                    filters['date__range'] = (first_day, last_day)
                except ValueError:
                    return ApiResponse.error("Oy yoki yil raqami noto'g'ri formatda")
            elif quarter and year:
                try:
                    year_int = int(year)
                    quarter_int = int(quarter)
                    # Chorakning birinchi va oxirgi oyini hisoblash
                    first_month = 3 * quarter_int - 2
                    last_month = 3 * quarter_int

                    quarter_start = timezone.make_aware(datetime(year_int, first_month, 1))
                    if last_month == 12:
                        quarter_end = timezone.make_aware(datetime(year_int + 1, 1, 1)) - timedelta(seconds=1)
                    else:
                        quarter_end = timezone.make_aware(datetime(year_int, last_month + 1, 1)) - timedelta(seconds=1)

                    filters['date__range'] = (quarter_start, quarter_end)
                except ValueError:
                    return ApiResponse.error("Chorak yoki yil raqami noto'g'ri formatda")
            elif year:
                try:
                    year_int = int(year)
                    year_start = timezone.make_aware(datetime(year_int, 1, 1))
                    year_end = timezone.make_aware(datetime(year_int + 1, 1, 1)) - timedelta(seconds=1)
                    filters['date__range'] = (year_start, year_end)
                except ValueError:
                    return ApiResponse.error("Yil raqami noto'g'ri formatda")

            # Transport filteri
            transport_id = request.GET.get('transport_id')
            if transport_id:
                try:
                    filters['transport_id'] = int(transport_id)
                except ValueError:
                    return ApiResponse.error("Transport ID raqam bo'lishi kerak")

            # Status filteri
            is_checked = request.GET.get('is_checked')
            if is_checked is not None:
                filters['is_checked'] = is_checked.lower() == 'true'

            # Asosiy so'rov
            queryset = TransportAttendance.objects.filter(**filters)

            # Statistika
            stats = self._calculate_stats(queryset, day is not None)

            response_data = {
                'items': TransportAttendanceSerializer(queryset, many=True).data,
                'total_count': queryset.count(),
                'stats': stats
            }

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))

    def _calculate_stats(self, queryset, is_specific_date=False):
        stats = {
            'attendance': {
                'total_count': queryset.count(),
                'checked_count': queryset.filter(is_checked=True).count(),
                'unchecked_count': queryset.filter(is_checked=False).count(),
            }
        }

        if is_specific_date:
            # Vaqtni string sifatida solishtirish
            stats['attendance'].update({
                'on_time_count': queryset.filter(
                    date__time__lte='09:00:00'
                ).count(),
                'late_count': queryset.filter(
                    date__time__gt='09:00:00'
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
        salary_stats = TransportSalary.objects.filter(
            transport__in=queryset.values('transport_id'),
            date__date__in=queryset.values('date__date')
        ).aggregate(
            total=Sum('salary') or 0,
            paid=Sum('salary', filter=Q(is_paid=True)) or 0,
            unpaid=Sum('salary', filter=Q(is_paid=False)) or 0
        )

        stats['salary'] = {
            'total': salary_stats['total'] or 0,
            'paid': salary_stats['paid'] or 0,
            'unpaid': salary_stats['unpaid'] or 0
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
                try:
                    year, month, day = date.split('-')
                    year, month, day = int(year), int(month), int(day)

                    # Kunning boshlanishi va oxirini hisoblash
                    day_start = make_aware(datetime.combine(datetime(year, month, day), datetime.min.time()))
                    day_end = make_aware(datetime.combine(datetime(year, month, day), datetime.max.time()))

                    filters['date__range'] = (day_start, day_end)
                except ValueError:
                    return ApiResponse.error("Sana formati noto'g'ri. Format: YYYY-MM-DD bo'lishi kerak")

            elif period == 'month' and date:
                try:
                    if '-' in date:
                        year, month = date.split('-')
                        year, month = int(year), int(month)
                        filters['date__year'] = year
                        filters['date__month'] = month
                    else:
                        return ApiResponse.error("Oy formati noto'g'ri. Format: YYYY-MM bo'lishi kerak")
                except ValueError:
                    return ApiResponse.error("Oy formati noto'g'ri. Format: YYYY-MM bo'lishi kerak")

            elif period == 'year' and date:
                try:
                    year = int(date)
                    filters['date__year'] = year
                except ValueError:
                    return ApiResponse.error("Yil formati noto'g'ri. Format: YYYY bo'lishi kerak")

            # To'lov status filterlari
            is_paid = request.GET.get('is_paid')
            if is_paid is not None:
                filters['is_paid'] = is_paid.lower() == 'true'

            # Transport filteri
            transport_id = request.GET.get('transport_id')
            if transport_id:
                try:
                    filters['transport_id'] = int(transport_id)
                except ValueError:
                    return ApiResponse.error("Transport ID raqam bo'lishi kerak")

            # Asosiy so'rov
            queryset = TransportSalary.objects.filter(**filters)

            # Natijani tayyorlash
            response_data = {
                'items': TransportSalarySerializer(queryset, many=True).data,
                'total_count': queryset.count(),
                'total_sum': queryset.aggregate(total=Sum('salary'))['total'] or 0,
                'paid_sum': queryset.filter(is_paid=True).aggregate(total=Sum('salary'))['total'] or 0,
                'unpaid_sum': queryset.filter(is_paid=False).aggregate(total=Sum('salary'))['total'] or 0
            }

            return ApiResponse.success(data=response_data)

        except Exception as e:
            return ApiResponse.error(str(e))
