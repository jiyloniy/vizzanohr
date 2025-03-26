from calendar import monthrange, month_name
from datetime import datetime, timedelta

from dateutil.relativedelta import relativedelta
from django.db.models import Sum, FloatField, Count, Avg
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import OrderGroup, Orders, SewigOutputs, Tarifications
from employer.models.models import Attendance, Employees, Group


class WeeklyProductionAnalyticsView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        try:
            branch_id = request.branch_id
            start_date_str = request.query_params.get('start_date')

            # Agar start_date berilmagan bo'lsa, joriy haftaning dushanbasidan boshlanadi
            today = timezone.now().date()
            if not start_date_str:
                # Joriy haftaning dushanbasini hisoblash
                start_date = today - timedelta(days=today.weekday())
            else:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()

            # Haftaning oxirgi kunini hisoblash (yakshanba)
            end_date = start_date + timedelta(days=6)

            # Hafta kunlari
            weekdays = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"]
            dates = [start_date + timedelta(days=i) for i in range(7)]
            date_strs = [d.strftime('%d.%m') for d in dates]

            # Faqat OrderGroup orqali guruhga bog'langan buyurtmalarni olish
            order_groups = OrderGroup.objects.filter(
                order__branch_id=branch_id,
                order__start_date__lte=end_date,
                order__end_date__gte=start_date
            ).select_related('order', 'group', 'submodel').all()

            # Unikal guruhlar ro'yxati
            group_ids = order_groups.values_list('group_id', flat=True).distinct()
            groups = Group.objects.filter(id__in=group_ids).select_related('department').all()

            # Natijalar uchun konteyner - jadval formatiga moslashtirish
            result = {
                "table_data": {
                    "headers": {
                        "date_headers": [d for d in date_strs],
                        "weekdays": weekdays
                    },
                    "rows": [],
                    "summary_row": {
                        "name": "Kunlik jami",
                        "production": [0] * 7,
                        "planned": [0] * 7,
                        "employees": [0] * 7,
                        "total": 0,
                        "plan_total": 0,
                        "efficiency": 0
                    },
                    "employee_row": {
                        "name": "Kunlik ishchilar",
                        "counts": [0] * 7,
                        "total": 0
                    }
                },
                "group_ranking": [],
                "top_performers": {
                    "best_group": None,
                    "worst_group": None,
                    "above_plan": [],
                    "below_plan": []
                },
                "summary": {
                    "total_production": 0,
                    "weekly_plan": 0,
                    "efficiency_percentage": 0,
                    "total_orders": 0,
                    "orders_details": []
                }
            }

            total_weekly_production = 0
            total_weekly_plan = 0
            total_employees = 0
            today_index = min(max((today - start_date).days, 0), 6)  # Bugungacha kunlar indeksi

            # Groupga bog'langan orderlar va submodellarni olish
            group_order_data = {}

            for order_group in order_groups:
                group_id = order_group.group_id

                if group_id not in group_order_data:
                    group_order_data[group_id] = {
                        'order_submodels': [],
                        'orders': set()
                    }

                group_order_data[group_id]['order_submodels'].append(order_group.submodel_id)
                group_order_data[group_id]['orders'].add(order_group.order_id)

            # Har bir guruh uchun ma'lumotlarni qayta ishlash
            group_efficiency_data = []

            for i, group in enumerate(groups):
                # Guruh uchun asosiy ma'lumotlarni tayyorlash
                group_name = f"{i + 1}-patok"  # Patok raqami

                # Ish vaqtini hisoblash
                dept = group.department
                start_time = dept.start_time
                end_time = dept.end_time
                break_time = dept.break_time

                start_minutes = start_time.hour * 60 + start_time.minute
                end_minutes = end_time.hour * 60 + end_time.minute
                work_minutes_per_day = end_minutes - start_minutes - break_time

                # Ushbu guruhga biriktirilgan OrderSubModel va Order larni olish
                if group.id in group_order_data:
                    assigned_submodels = group_order_data[group.id]['order_submodels']
                    order_ids = group_order_data[group.id]['orders']
                else:
                    assigned_submodels = []
                    order_ids = set()

                # Buyurtmalar bo'yicha jami quantity - hafta davomida bajarilishi kerak bo'lgan miqdor
                total_orders_quantity = Orders.objects.filter(
                    id__in=order_ids
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Har bir submodel uchun bir xodim bir kunda nechta tikishini hisoblash
                submodel_capacities = []
                for submodel_id in assigned_submodels:
                    # Tarifications modelidan har bir tartib uchun vaqt olish
                    tarifs = Tarifications.objects.filter(
                        tarification_category__submodel_id=submodel_id
                    )

                    # Bitta mahsulot uchun jami vaqt (sekund)
                    total_seconds = tarifs.aggregate(total=Coalesce(Sum('second'), 0, output_field=FloatField()))[
                                        'total'] or 0

                    # Sekundlarni minutlarga o'girish
                    total_minutes = total_seconds / 60

                    # Bir kunda bir xodim nechta tikishi mumkin
                    if total_minutes > 0:
                        units_per_day_per_employee = work_minutes_per_day / total_minutes
                    else:
                        units_per_day_per_employee = 0

                    submodel_capacities.append({
                        'submodel_id': submodel_id,
                        'total_minutes': total_minutes,
                        'units_per_day': units_per_day_per_employee
                    })

                # Agar submodellar bo'lmasa, default qiymat
                if not submodel_capacities:
                    avg_units_per_day = 0
                else:
                    # O'rtacha bir kunda bir xodim nechta tikishi mumkin
                    avg_units_per_day = sum(item['units_per_day'] for item in submodel_capacities) / len(
                        submodel_capacities)

                # Davomat ma'lumotlarini yig'ish (ABSENT bo'lmagan barcha xodimlar)
                daily_attendance = []
                for j, date in enumerate(dates):
                    # Shu kundagi davomat
                    attendance_count = Attendance.objects.filter(
                        employee__group=group,
                        date=date
                    ).exclude(status='ABSENT').count()

                    daily_attendance.append(attendance_count)

                    # Umumiy davomat hisobotiga qo'shish
                    result['table_data']['summary_row']['employees'][j] += attendance_count
                    result['table_data']['employee_row']['counts'][j] += attendance_count

                # Kunlik plan: xodimlar * o'rtacha bir kunda tikilishi mumkin bo'lgan mahsulot
                daily_plan = [round(attendance * avg_units_per_day) for attendance in daily_attendance]

                # Plan hisoblashda buyurtma hajmini ham hisobga olish
                # Agar buyurtma hajmi kichik bo'lsa, u holda xodimlar samaradorligi asosidagi plandan
                # kichik qiymat olinadi
                hafta_kunlari = 7
                daily_order_plan = total_orders_quantity / hafta_kunlari  # Bir kunda o'rtacha

                # Kunlik plan - samaradorlik va buyurtma hajmini hisobga olish
                adjusted_daily_plan = []
                for dp in daily_plan:
                    if daily_order_plan < dp:
                        # Agar buyurtma hajmi kichik bo'lsa, buyurtma hajmi asosida plan belgilanadi
                        adjusted_daily_plan.append(round(daily_order_plan))
                    else:
                        # Aks holda, xodimlar samaradorligi asosida plan belgilanadi
                        adjusted_daily_plan.append(dp)

                # Ishlab chiqarish ma'lumotlarini yig'ish
                daily_production = [0] * 7
                actual_total_production = 0

                # Har bir kun uchun ishlab chiqarilgan mahsulotlar
                for j, date in enumerate(dates):
                    # O'tgan kunlar uchun haqiqiy ishlab chiqarish ma'lumotlari
                    if date <= today:
                        production = SewigOutputs.objects.filter(
                            order_submodel_id__in=assigned_submodels,
                            created_at__date=date
                        ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                        daily_production[j] = production
                        actual_total_production += production

                        # Umumiy kun bo'yicha ishlab chiqarishga qo'shish
                        result['table_data']['summary_row']['production'][j] += production

                    # Umumiy planga qo'shish
                    result['table_data']['summary_row']['planned'][j] += adjusted_daily_plan[j]

                # Haftalik rejani hisoblash - har bir kun rejalarining yig'indisi
                weekly_plan = sum(adjusted_daily_plan)

                # Xodimlar soni
                active_employees = Employees.objects.filter(
                    group=group,
                    status='ACTIVE'
                ).count()
                total_employees += active_employees

                # Samaradorlik
                efficiency = (actual_total_production / weekly_plan * 100) if weekly_plan > 0 else 0

                # Jadval uchun qator ma'lumotini tayyorlash
                row_data = {
                    "id": group.id,
                    "display_name": group.name,
                    "production": daily_production,
                    "plan": adjusted_daily_plan,
                    "employees": daily_attendance,
                    "total": actual_total_production,
                    "plan_total": weekly_plan,
                    "efficiency": round(efficiency, 2),
                    "foiz": round(efficiency, 2)  # Rasmdagi "Foiz" ustuni uchun
                }

                # Jadvalga qo'shish
                result["table_data"]["rows"].append(row_data)

                # Guruh reytingi uchun ma'lumot saqlash
                group_efficiency_data.append({
                    "id": group.id,
                    "display_name": group.name,
                    "efficiency": efficiency,
                    "total_production": actual_total_production,
                    "plan": weekly_plan,
                    "row_data": row_data
                })

                # Umumiy ma'lumotlarga qo'shish
                total_weekly_production += actual_total_production
                total_weekly_plan += weekly_plan

            # Umumiy ma'lumotlarni hisoblash
            result['table_data']['summary_row']['total'] = total_weekly_production
            result['table_data']['summary_row']['plan_total'] = total_weekly_plan
            result['table_data']['summary_row']['efficiency'] = round(
                (total_weekly_production / total_weekly_plan * 100), 2) if total_weekly_plan > 0 else 0

            result['table_data']['employee_row']['total'] = sum(result['table_data']['employee_row']['counts'])

            # Guruhlarni samaradorlik bo'yicha tartiblash
            group_efficiency_data.sort(key=lambda x: x["efficiency"], reverse=True)

            # Eng samarali va eng kam samarali guruhlarni aniqlash
            if group_efficiency_data:
                result["top_performers"]["best_group"] = group_efficiency_data[0]["row_data"]
                result["top_performers"]["worst_group"] = group_efficiency_data[-1]["row_data"]

                # Plan ustidagi va ostidagi guruhlar
                for group in group_efficiency_data:
                    if group["efficiency"] >= 100:
                        result["top_performers"]["above_plan"].append(group["row_data"])
                    else:
                        result["top_performers"]["below_plan"].append(group["row_data"])

                    # Reytingni tuzish
                    # Reytingni tuzish
                    for rank, group in enumerate(group_efficiency_data, 1):
                        result["group_ranking"].append({
                            "rank": rank,
                            "id": group["id"],
                            "name": group["name"],
                            "display_name": group["display_name"],
                            "efficiency": round(group["efficiency"], 2),
                            "total_production": group["total_production"],
                            "plan": round(group["plan"]),
                            "above_plan": group["efficiency"] >= 100
                        })

                    # Buyurtmalar bo'yicha ma'lumotlar
                    order_ids = set()
                    for data in group_order_data.values():
                        order_ids.update(data['orders'])

                    orders = Orders.objects.filter(id__in=order_ids).select_related('contragent').all()

                    orders_data = []
                    for order in orders:
                        # Ushbu buyurtmaga bog'langan submodellar
                        submodel_ids = []
                        for group_id, data in group_order_data.items():
                            if order.id in data['orders']:
                                submodel_ids.extend(data['order_submodels'])

                        # Ushbu hafta davomida ishlab chiqarilgan miqdor
                        weekly_produced = SewigOutputs.objects.filter(
                            order_submodel_id__in=submodel_ids,
                            created_at__date__range=(start_date, end_date)
                        ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                        # Bajarilish foizi
                        completion_percentage = (weekly_produced / order.quantity * 100) if order.quantity > 0 else 0

                        orders_data.append({
                            "id": order.id,
                            "name": order.name,
                            "contragent": order.contragent.name if order.contragent else "N/A",
                            "quantity": order.quantity,
                            "weekly_produced": weekly_produced,
                            "completion_percentage": round(completion_percentage, 2),
                            "remaining": max(0, order.quantity - weekly_produced)
                        })

                    # Umumiy haftalik summary
                    result["summary"] = {
                        "total_production": total_weekly_production,
                        "weekly_plan": round(total_weekly_plan),
                        "efficiency_percentage": round((total_weekly_production / total_weekly_plan * 100),
                                                       2) if total_weekly_plan > 0 else 0,
                        "total_orders": len(orders_data),
                        "orders_details": orders_data
                    }

                    return ApiResponse.success(result)

        except Exception as e:
            import traceback
            return ApiResponse.error(message=str(e), status=400)


class MonthlyProductionAnalyticsView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        try:
            branch_id = request.branch_id
            year = request.query_params.get('year')
            month = request.query_params.get('month')

            # Agar yil va oy berilmagan bo'lsa, joriy oyni olish
            today = timezone.now().date()
            if not year or not month:
                year = today.year
                month = today.month
            else:
                year = int(year)
                month = int(month)

            # Oy boshidan va oxirigacha bo'lgan vaqt oralig'ini hisoblash
            start_date = datetime(year, month, 1).date()
            _, last_day = monthrange(year, month)
            end_date = datetime(year, month, last_day).date()

            # Oydagi kunlar soni
            days_in_month = (end_date - start_date).days + 1

            # Kunlar ro'yxati
            dates = [start_date + timedelta(days=i) for i in range(days_in_month)]
            date_strs = [d.strftime('%d.%m') for d in dates]
            weekdays = [d.strftime('%A')[:3] for d in dates]  # Hafta kunlarining qisqartmasi

            # Faqat OrderGroup orqali guruhga bog'langan buyurtmalarni olish
            order_groups = OrderGroup.objects.filter(
                order__branch_id=branch_id,
                order__start_date__lte=end_date,
                order__end_date__gte=start_date
            ).select_related('order', 'group', 'submodel').all()

            # Unikal guruhlar ro'yxati
            group_ids = order_groups.values_list('group_id', flat=True).distinct()
            groups = Group.objects.filter(id__in=group_ids).select_related('department').all()

            # Natijalar uchun konteyner - jadval formatiga moslashtirish
            result = {
                "period": {
                    "year": year,
                    "month": month,
                    "month_name": datetime(year, month, 1).strftime('%B'),
                    "start_date": start_date.strftime('%Y-%m-%d'),
                    "end_date": end_date.strftime('%Y-%m-%d'),
                    "days_in_month": days_in_month
                },
                "table_data": {
                    "headers": {
                        "date_headers": date_strs,
                        "weekdays": weekdays
                    },
                    "rows": [],
                    "summary_row": {
                        "name": "Kunlik jami",
                        "production": [0] * days_in_month,
                        "planned": [0] * days_in_month,
                        "employees": [0] * days_in_month,
                        "total": 0,
                        "plan_total": 0,
                        "efficiency": 0
                    },
                    "employee_row": {
                        "name": "Kunlik ishchilar",
                        "counts": [0] * days_in_month,
                        "total": 0
                    }
                },
                "group_ranking": [],
                "top_performers": {
                    "best_group": None,
                    "worst_group": None,
                    "above_plan": [],
                    "below_plan": []
                },
                "summary": {
                    "total_production": 0,
                    "monthly_plan": 0,
                    "efficiency_percentage": 0,
                    "total_orders": 0,
                    "orders_details": []
                },
                "production_trend": {
                    "daily": [],
                    "weekly": [],
                    "comparison_with_previous_month": {
                        "current_month": 0,
                        "previous_month": 0,
                        "percentage_change": 0
                    }
                }
            }

            total_month_production = 0
            total_month_plan = 0
            today_index = min(max((today - start_date).days, 0),
                              days_in_month - 1) if today >= start_date and today <= end_date else days_in_month - 1

            # Oylik trend ma'lumotlari uchun
            # O'tgan oy ma'lumotlarini olish
            previous_month_start = start_date - relativedelta(months=1)
            previous_month_end = end_date - relativedelta(months=1)

            previous_month_production = SewigOutputs.objects.filter(
                order_submodel__order_model__order__branch_id=branch_id,
                created_at__date__range=(previous_month_start, previous_month_end)
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

            # Kunlik trend ma'lumotlarini olish
            daily_trend_data = []
            for date in dates:
                daily_production = SewigOutputs.objects.filter(
                    order_submodel__order_model__order__branch_id=branch_id,
                    created_at__date=date
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                daily_trend_data.append({
                    "date": date.strftime('%d.%m'),
                    "weekday": date.strftime('%A')[:3],
                    "production": daily_production
                })

            # Haftalik trend ma'lumotlarini olish
            weekly_trend_data = []
            week_start = start_date
            week_index = 1

            while week_start <= end_date:
                week_end = min(week_start + timedelta(days=6), end_date)

                weekly_production = SewigOutputs.objects.filter(
                    order_submodel__order_model__order__branch_id=branch_id,
                    created_at__date__range=(week_start, week_end)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                weekly_trend_data.append({
                    "week": f"Hafta {week_index} ({week_start.strftime('%d.%m')}-{week_end.strftime('%d.%m')})",
                    "production": weekly_production,
                    "start_date": week_start.strftime('%Y-%m-%d'),
                    "end_date": week_end.strftime('%Y-%m-%d')
                })

                week_start = week_end + timedelta(days=1)
                week_index += 1

            # Groupga bog'langan orderlar va submodellarni olish
            group_order_data = {}

            for order_group in order_groups:
                group_id = order_group.group_id

                if group_id not in group_order_data:
                    group_order_data[group_id] = {
                        'order_submodels': [],
                        'orders': set()
                    }

                group_order_data[group_id]['order_submodels'].append(order_group.submodel_id)
                group_order_data[group_id]['orders'].add(order_group.order_id)

            # Har bir guruh uchun ma'lumotlarni qayta ishlash
            group_efficiency_data = []

            for i, group in enumerate(groups):
                # Guruh uchun asosiy ma'lumotlarni tayyorlash
                group_name = f"{i + 1}-patok"  # Patok raqami

                # Ish vaqtini hisoblash
                dept = group.department
                start_time = dept.start_time
                end_time = dept.end_time
                break_time = dept.break_time

                start_minutes = start_time.hour * 60 + start_time.minute
                end_minutes = end_time.hour * 60 + end_time.minute
                work_minutes_per_day = end_minutes - start_minutes - break_time

                # Ushbu guruhga biriktirilgan OrderSubModel va Order larni olish
                if group.id in group_order_data:
                    assigned_submodels = group_order_data[group.id]['order_submodels']
                    order_ids = group_order_data[group.id]['orders']
                else:
                    assigned_submodels = []
                    order_ids = set()

                # Buyurtmalar bo'yicha jami quantity - oy davomida bajarilishi kerak bo'lgan miqdor
                total_orders_quantity = Orders.objects.filter(
                    id__in=order_ids
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Har bir submodel uchun bir xodim bir kunda nechta tikishini hisoblash
                submodel_capacities = []
                for submodel_id in assigned_submodels:
                    # Tarifications modelidan har bir tartib uchun vaqt olish
                    tarifs = Tarifications.objects.filter(
                        tarification_category__submodel_id=submodel_id
                    )

                    # Bitta mahsulot uchun jami vaqt (sekund)
                    total_seconds = tarifs.aggregate(total=Coalesce(Sum('second'), 0, output_field=FloatField()))[
                                        'total'] or 0

                    # Sekundlarni minutlarga o'girish
                    total_minutes = total_seconds / 60

                    # Bir kunda bir xodim nechta tikishi mumkin
                    if total_minutes > 0:
                        units_per_day_per_employee = work_minutes_per_day / total_minutes
                    else:
                        units_per_day_per_employee = 0

                    submodel_capacities.append({
                        'submodel_id': submodel_id,
                        'total_minutes': total_minutes,
                        'units_per_day': units_per_day_per_employee
                    })

                # Agar submodellar bo'lmasa, default qiymat
                if not submodel_capacities:
                    avg_units_per_day = 0
                else:
                    # O'rtacha bir kunda bir xodim nechta tikishi mumkin
                    avg_units_per_day = sum(item['units_per_day'] for item in submodel_capacities) / len(
                        submodel_capacities)

                # Davomat ma'lumotlarini yig'ish (ABSENT bo'lmagan barcha xodimlar)
                daily_attendance = []
                for j, date in enumerate(dates):
                    # Shu kundagi davomat
                    attendance_count = Attendance.objects.filter(
                        employee__group=group,
                        date=date
                    ).exclude(status='ABSENT').count()

                    daily_attendance.append(attendance_count)

                    # Umumiy davomat hisobotiga qo'shish
                    result['table_data']['summary_row']['employees'][j] += attendance_count
                    result['table_data']['employee_row']['counts'][j] += attendance_count

                # Kunlik plan: xodimlar * o'rtacha bir kunda tikilishi mumkin bo'lgan mahsulot
                daily_plan = [round(attendance * avg_units_per_day) for attendance in daily_attendance]

                # Plan hisoblashda buyurtma hajmini ham hisobga olish
                daily_order_plan = total_orders_quantity / days_in_month  # Bir kunda o'rtacha

                # Kunlik plan - samaradorlik va buyurtma hajmini hisobga olish
                adjusted_daily_plan = []
                for dp in daily_plan:
                    if daily_order_plan < dp:
                        # Agar buyurtma hajmi kichik bo'lsa, buyurtma hajmi asosida plan belgilanadi
                        adjusted_daily_plan.append(round(daily_order_plan))
                    else:
                        # Aks holda, xodimlar samaradorligi asosida plan belgilanadi
                        adjusted_daily_plan.append(dp)

                # Ishlab chiqarish ma'lumotlarini yig'ish
                daily_production = [0] * days_in_month
                actual_total_production = 0

                # Har bir kun uchun ishlab chiqarilgan mahsulotlar
                for j, date in enumerate(dates):
                    # O'tgan kunlar uchun haqiqiy ishlab chiqarish ma'lumotlari
                    if date <= today:
                        production = SewigOutputs.objects.filter(
                            order_submodel_id__in=assigned_submodels,
                            created_at__date=date
                        ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                        daily_production[j] = production
                        actual_total_production += production

                        # Umumiy kun bo'yicha ishlab chiqarishga qo'shish
                        result['table_data']['summary_row']['production'][j] += production

                    # Umumiy planga qo'shish
                    result['table_data']['summary_row']['planned'][j] += adjusted_daily_plan[j]

                # Oylik rejani hisoblash - har bir kun rejalarining yig'indisi
                monthly_plan = sum(adjusted_daily_plan)

                # Xodimlar soni
                active_employees = Employees.objects.filter(
                    group=group,
                    status='ACTIVE'
                ).count()

                # Samaradorlik
                efficiency = (actual_total_production / monthly_plan * 100) if monthly_plan > 0 else 0

                # Jadval uchun qator ma'lumotini tayyorlash
                row_data = {
                    "id": group.id,
                    "display_name": group.name,
                    "production": daily_production,
                    "plan": adjusted_daily_plan,
                    "employees": daily_attendance,
                    "total": actual_total_production,
                    "plan_total": monthly_plan,
                    "efficiency": round(efficiency, 2),
                    "foiz": round(efficiency, 2)  # Rasmdagi "Foiz" ustuni uchun
                }

                # Jadvalga qo'shish
                result["table_data"]["rows"].append(row_data)

                # Guruh reytingi uchun ma'lumot saqlash
                # Guruh reytingi uchun ma'lumot saqlash
                group_efficiency_data.append({
                    "id": group.id,
                    "display_name": group.name,
                    "efficiency": efficiency,
                    "total_production": actual_total_production,
                    "plan": monthly_plan,
                    "row_data": row_data
                })

                # Umumiy ma'lumotlarga qo'shish
                total_month_production += actual_total_production
                total_month_plan += monthly_plan

                # Umumiy ma'lumotlarni hisoblash
            result['table_data']['summary_row']['total'] = total_month_production
            result['table_data']['summary_row']['plan_total'] = total_month_plan
            result['table_data']['summary_row']['efficiency'] = round((total_month_production / total_month_plan * 100),
                                                                      2) if total_month_plan > 0 else 0

            result['table_data']['employee_row']['total'] = sum(
                result['table_data']['employee_row']['counts']) // days_in_month  # O'rtacha kunlik ishchilar

            # Guruhlarni samaradorlik bo'yicha tartiblash
            group_efficiency_data.sort(key=lambda x: x["efficiency"], reverse=True)

            # Eng samarali va eng kam samarali guruhlarni aniqlash
            if group_efficiency_data:
                result["top_performers"]["best_group"] = group_efficiency_data[0]["row_data"]
                result["top_performers"]["worst_group"] = group_efficiency_data[-1]["row_data"]

                # Plan ustidagi va ostidagi guruhlar
                for group in group_efficiency_data:
                    if group["efficiency"] >= 100:
                        result["top_performers"]["above_plan"].append(group["row_data"])
                    else:
                        result["top_performers"]["below_plan"].append(group["row_data"])

            # Reytingni tuzish
            for rank, group in enumerate(group_efficiency_data, 1):
                result["group_ranking"].append({
                    "rank": rank,
                    "id": group["id"],
                    "display_name": group["display_name"],
                    "efficiency": round(group["efficiency"], 2),
                    "total_production": group["total_production"],
                    "plan": round(group["plan"]),
                    "above_plan": group["efficiency"] >= 100
                })

            # Buyurtmalar bo'yicha ma'lumotlar
            order_ids = set()
            for data in group_order_data.values():
                order_ids.update(data['orders'])

            orders = Orders.objects.filter(id__in=order_ids).select_related('contragent').all()

            orders_data = []
            for order in orders:
                # Ushbu buyurtmaga bog'langan submodellar
                submodel_ids = []
                for group_id, data in group_order_data.items():
                    if order.id in data['orders']:
                        submodel_ids.extend(data['order_submodels'])

                # Ushbu oy davomida ishlab chiqarilgan miqdor
                monthly_produced = SewigOutputs.objects.filter(
                    order_submodel_id__in=submodel_ids,
                    created_at__date__range=(start_date, end_date)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Bajarilish foizi
                completion_percentage = (monthly_produced / order.quantity * 100) if order.quantity > 0 else 0

                orders_data.append({
                    "id": order.id,
                    "name": order.name,
                    "contragent": order.contragent.name if order.contragent else "N/A",
                    "quantity": order.quantity,
                    "monthly_produced": monthly_produced,
                    "completion_percentage": round(completion_percentage, 2),
                    "remaining": max(0, order.quantity - monthly_produced)
                })

            # Trend ma'lumotlarini yakunlash
            result["production_trend"]["daily"] = daily_trend_data
            result["production_trend"]["weekly"] = weekly_trend_data

            # O'tgan oy bilan taqqoslash
            percentage_change = 0
            if previous_month_production > 0:
                percentage_change = (
                        (total_month_production - previous_month_production) / previous_month_production * 100)

            result["production_trend"]["comparison_with_previous_month"] = {
                "current_month": total_month_production,
                "previous_month": previous_month_production,
                "percentage_change": round(percentage_change, 2)
            }

            # Umumiy oylik summary
            result["summary"] = {
                "total_production": total_month_production,
                "monthly_plan": round(total_month_plan),
                "efficiency_percentage": round((total_month_production / total_month_plan * 100),
                                               2) if total_month_plan > 0 else 0,
                "total_orders": len(orders_data),
                "orders_details": orders_data
            }

            return ApiResponse.success(result)

        except Exception as e:
            import traceback
            return ApiResponse.error(message=str(e), status=400)


class YearlyProductionAnalyticsView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]

    def get(self, request):
        try:
            branch_id = request.branch_id
            year = request.query_params.get('year')

            # Agar yil berilmagan bo'lsa, joriy yilni olish
            today = timezone.now().date()
            if not year:
                year = today.year
            else:
                year = int(year)

            # Yil boshidan va oxirigacha bo'lgan vaqt oralig'ini hisoblash
            start_date = datetime(year, 1, 1).date()
            end_date = datetime(year, 12, 31).date()

            # Oylar ro'yxatini yaratish
            months = []
            month_names = []

            for month_num in range(1, 13):
                month_start = datetime(year, month_num, 1).date()
                month_end = (month_start + relativedelta(months=1) - timedelta(days=1))

                months.append({
                    'number': month_num,
                    'name': month_name[month_num],
                    'start_date': month_start,
                    'end_date': month_end
                })
                month_names.append(month_name[month_num])

            # Faqat OrderGroup orqali guruhga bog'langan buyurtmalarni olish
            order_groups = OrderGroup.objects.filter(
                order__branch_id=branch_id,
                order__start_date__lte=end_date,
                order__end_date__gte=start_date
            ).select_related('order', 'group', 'submodel').all()

            # Unikal guruhlar ro'yxati
            group_ids = order_groups.values_list('group_id', flat=True).distinct()
            groups = Group.objects.filter(id__in=group_ids).select_related('department').all()

            # Natijalar uchun konteyner - jadval formatiga moslashtirish
            result = {
                "period": {
                    "year": year,
                    "start_date": start_date.strftime('%Y-%m-%d'),
                    "end_date": end_date.strftime('%Y-%m-%d')
                },
                "table_data": {
                    "headers": {
                        "month_names": month_names
                    },
                    "rows": [],
                    "summary_row": {
                        "name": "Oylik jami",
                        "production": [0] * 12,
                        "planned": [0] * 12,
                        "total": 0,
                        "plan_total": 0,
                        "efficiency": 0
                    }
                },
                "group_ranking": [],
                "top_performers": {
                    "best_group": None,
                    "worst_group": None,
                    "above_plan": [],
                    "below_plan": []
                },
                "summary": {
                    "total_production": 0,
                    "yearly_plan": 0,
                    "efficiency_percentage": 0,
                    "total_orders": 0,
                    "orders_details": []
                },
                "production_trend": {
                    "monthly": [],
                    "quarterly": [],
                    "comparison_with_previous_year": {
                        "current_year": 0,
                        "previous_year": 0,
                        "percentage_change": 0
                    }
                }
            }

            total_year_production = 0
            total_year_plan = 0

            # Oylik trend ma'lumotlarni olish
            monthly_trend_data = []
            for month in months:
                monthly_production = SewigOutputs.objects.filter(
                    order_submodel__order_model__order__branch_id=branch_id,
                    created_at__date__range=(month['start_date'], month['end_date'])
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                monthly_trend_data.append({
                    "month": month['name'],
                    "month_number": month['number'],
                    "production": monthly_production
                })

            # Chorak bo'yicha trend ma'lumotlarni olish
            quarterly_trend_data = []
            for quarter in range(1, 5):
                quarter_start_month = (quarter - 1) * 3 + 1
                quarter_end_month = quarter * 3

                quarter_start = datetime(year, quarter_start_month, 1).date()
                quarter_end = (
                        datetime(year, quarter_end_month, 1).date() + relativedelta(months=1) - timedelta(days=1))

                quarterly_production = SewigOutputs.objects.filter(
                    order_submodel__order_model__order__branch_id=branch_id,
                    created_at__date__range=(quarter_start, quarter_end)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                quarterly_trend_data.append({
                    "quarter": f"{quarter}-chorak",
                    "start_date": quarter_start.strftime('%Y-%m-%d'),
                    "end_date": quarter_end.strftime('%Y-%m-%d'),
                    "production": quarterly_production
                })

            # O'tgan yil ma'lumotlarini olish
            previous_year_start = datetime(year - 1, 1, 1).date()
            previous_year_end = datetime(year - 1, 12, 31).date()

            previous_year_production = SewigOutputs.objects.filter(
                order_submodel__order_model__order__branch_id=branch_id,
                created_at__date__range=(previous_year_start, previous_year_end)
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

            # Groupga bog'langan orderlar va submodellarni olish
            group_order_data = {}

            for order_group in order_groups:
                group_id = order_group.group_id

                if group_id not in group_order_data:
                    group_order_data[group_id] = {
                        'order_submodels': [],
                        'orders': set()
                    }

                group_order_data[group_id]['order_submodels'].append(order_group.submodel_id)
                group_order_data[group_id]['orders'].add(order_group.order_id)

            # Har bir guruh uchun ma'lumotlarni qayta ishlash
            group_efficiency_data = []

            for i, group in enumerate(groups):
                # Guruh uchun asosiy ma'lumotlarni tayyorlash
                group_name = f"{i + 1}-patok"  # Patok raqami

                # Ish vaqtini hisoblash
                dept = group.department
                start_time = dept.start_time
                end_time = dept.end_time
                break_time = dept.break_time

                start_minutes = start_time.hour * 60 + start_time.minute
                end_minutes = end_time.hour * 60 + end_time.minute
                work_minutes_per_day = end_minutes - start_minutes - break_time

                # Ushbu guruhga biriktirilgan OrderSubModel va Order larni olish
                if group.id in group_order_data:
                    assigned_submodels = group_order_data[group.id]['order_submodels']
                    order_ids = group_order_data[group.id]['orders']
                else:
                    assigned_submodels = []
                    order_ids = set()

                # Buyurtmalar bo'yicha jami quantity - yil davomida bajarilishi kerak bo'lgan miqdor
                total_orders_quantity = Orders.objects.filter(
                    id__in=order_ids
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Har bir submodel uchun bir xodim bir kunda nechta tikishini hisoblash
                submodel_capacities = []
                for submodel_id in assigned_submodels:
                    # Tarifications modelidan har bir tartib uchun vaqt olish
                    tarifs = Tarifications.objects.filter(
                        tarification_category__submodel_id=submodel_id
                    )

                    # Bitta mahsulot uchun jami vaqt (sekund)
                    total_seconds = tarifs.aggregate(total=Coalesce(Sum('second'), 0, output_field=FloatField()))[
                                        'total'] or 0

                    # Sekundlarni minutlarga o'girish
                    total_minutes = total_seconds / 60

                    # Bir kunda bir xodim nechta tikishi mumkin
                    if total_minutes > 0:
                        units_per_day_per_employee = work_minutes_per_day / total_minutes
                    else:
                        units_per_day_per_employee = 0

                    submodel_capacities.append({
                        'submodel_id': submodel_id,
                        'total_minutes': total_minutes,
                        'units_per_day': units_per_day_per_employee
                    })

                # Agar submodellar bo'lmasa, default qiymat
                if not submodel_capacities:
                    avg_units_per_day = 0
                else:
                    # O'rtacha bir kunda bir xodim nechta tikishi mumkin
                    avg_units_per_day = sum(item['units_per_day'] for item in submodel_capacities) / len(
                        submodel_capacities)

                # Har oy uchun mahsulot va plan ma'lumotlarini olish
                monthly_production = []
                monthly_plan = []
                actual_total_production = 0

                for month in months:
                    # O'rtacha xodimlar soni bu oy uchun
                    avg_employees = Attendance.objects.filter(
                        employee__group=group,
                        date__range=(month['start_date'], month['end_date'])
                    ).exclude(status='ABSENT').values('date').annotate(
                        count=Count('id')
                    ).aggregate(avg=Coalesce(Avg('count'), 0, output_field=FloatField()))['avg'] or 0

                    # Oy davomidagi ish kunlari (taxminiy)
                    work_days = 22  # O'rtacha bir oyda 22 ish kuni

                    # Ishlab chiqarish plani
                    month_plan = round(avg_employees * avg_units_per_day * work_days)

                    # Plan hisoblashda buyurtma hajmini ham hisobga olish
                    month_order_plan = total_orders_quantity / 12  # Bir oyda o'rtacha

                    # Kichik qiymatni olish
                    if month_order_plan < month_plan and month_order_plan > 0:
                        month_plan = round(month_order_plan)

                    # Haqiqiy ishlab chiqarish
                    production = SewigOutputs.objects.filter(
                        order_submodel_id__in=assigned_submodels,
                        created_at__date__range=(month['start_date'], month['end_date'])
                    ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                    monthly_production.append(production)
                    monthly_plan.append(month_plan)

                    actual_total_production += production

                    # Umumiy oylik ishlab chiqarishga qo'shish
                    result['table_data']['summary_row']['production'][month['number'] - 1] += production
                    result['table_data']['summary_row']['planned'][month['number'] - 1] += month_plan

                # Yillik rejani hisoblash - har bir oy rejalarining yig'indisi
                yearly_plan = sum(monthly_plan)

                # Samaradorlik
                efficiency = (actual_total_production / yearly_plan * 100) if yearly_plan > 0 else 0

                # Jadval uchun qator ma'lumotini tayyorlash
                row_data = {
                    "id": group.id,
                    "name": group_name,
                    "display_name": group.name,
                    "production": monthly_production,
                    "plan": monthly_plan,
                    "total": actual_total_production,
                    "plan_total": yearly_plan,
                    "efficiency": round(efficiency, 2),
                    "foiz": round(efficiency, 2)  # Rasmdagi "Foiz" ustuni uchun
                }

                # Jadvalga qo'shish
                result["table_data"]["rows"].append(row_data)

                # Guruh reytingi uchun ma'lumot saqlash
                group_efficiency_data.append({
                    "id": group.id,
                    "name": group_name,
                    "display_name": group.name,
                    "efficiency": efficiency,
                    "total_production": actual_total_production,
                    "plan": yearly_plan,
                    "row_data": row_data
                })

                # Umumiy ma'lumotlarga qo'shish
                total_year_production += actual_total_production
                total_year_plan += yearly_plan

            # Umumiy ma'lumotlarni hisoblash
            result['table_data']['summary_row']['total'] = total_year_production
            result['table_data']['summary_row']['plan_total'] = total_year_plan
            result['table_data']['summary_row']['efficiency'] = round((total_year_production / total_year_plan * 100),
                                                                      2) if total_year_plan > 0 else 0

            # Guruhlarni samaradorlik bo'yicha tartiblash
            group_efficiency_data.sort(key=lambda x: x["efficiency"], reverse=True)

            # Eng samarali va eng kam samarali guruhlarni aniqlash
            # Eng samarali va eng kam samarali guruhlarni aniqlash
            if group_efficiency_data:
                result["top_performers"]["best_group"] = group_efficiency_data[0]["row_data"]
                result["top_performers"]["worst_group"] = group_efficiency_data[-1]["row_data"]

                # Plan ustidagi va ostidagi guruhlar
                for group in group_efficiency_data:
                    if group["efficiency"] >= 100:
                        result["top_performers"]["above_plan"].append(group["row_data"])
                    else:
                        result["top_performers"]["below_plan"].append(group["row_data"])

            # Reytingni tuzish
            for rank, group in enumerate(group_efficiency_data, 1):
                result["group_ranking"].append({
                    "rank": rank,
                    "id": group["id"],
                    "name": group["name"],
                    "display_name": group["display_name"],
                    "efficiency": round(group["efficiency"], 2),
                    "total_production": group["total_production"],
                    "plan": round(group["plan"]),
                    "above_plan": group["efficiency"] >= 100
                })

            # Buyurtmalar bo'yicha ma'lumotlar
            order_ids = set()
            for data in group_order_data.values():
                order_ids.update(data['orders'])

            orders = Orders.objects.filter(id__in=order_ids).select_related('contragent').all()

            orders_data = []
            for order in orders:
                # Ushbu buyurtmaga bog'langan submodellar
                submodel_ids = []
                for group_id, data in group_order_data.items():
                    if order.id in data['orders']:
                        submodel_ids.extend(data['order_submodels'])

                # Ushbu yil davomida ishlab chiqarilgan miqdor
                yearly_produced = SewigOutputs.objects.filter(
                    order_submodel_id__in=submodel_ids,
                    created_at__date__range=(start_date, end_date)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Bajarilish foizi
                completion_percentage = (yearly_produced / order.quantity * 100) if order.quantity > 0 else 0

                orders_data.append({
                    "id": order.id,
                    "name": order.name,
                    "contragent": order.contragent.name if order.contragent else "N/A",
                    "quantity": order.quantity,
                    "yearly_produced": yearly_produced,
                    "completion_percentage": round(completion_percentage, 2),
                    "remaining": max(0, order.quantity - yearly_produced)
                })

            # Trend ma'lumotlarini yakunlash
            result["production_trend"]["monthly"] = monthly_trend_data
            result["production_trend"]["quarterly"] = quarterly_trend_data

            # O'tgan yil bilan taqqoslash
            percentage_change = 0
            if previous_year_production > 0:
                percentage_change = (
                        (total_year_production - previous_year_production) / previous_year_production * 100)

            result["production_trend"]["comparison_with_previous_year"] = {
                "current_year": total_year_production,
                "previous_year": previous_year_production,
                "percentage_change": round(percentage_change, 2)
            }

            # Umumiy yillik summary
            result["summary"] = {
                "total_production": total_year_production,
                "yearly_plan": round(total_year_plan),
                "efficiency_percentage": round((total_year_production / total_year_plan * 100),
                                               2) if total_year_plan > 0 else 0,
                "total_orders": len(orders_data),
                "orders_details": orders_data
            }

            return ApiResponse.success(result)

        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)




class ProductionEfficiencyAnalysisView(APIView):
    authentication_classes = [PHPJWTAuthentication]
    permission_classes = [OnlyCeo]
    def get(self, request):
        try:
            branch_id = request.branch_id
            period = request.query_params.get('period', 'month')  # month, quarter, year
            date_str = request.query_params.get('date')

            # Davr uchun vaqt oralig'ini aniqlash
            today = timezone.now().date()
            if date_str:
                # Berilgan sana asosida davr yaratish
                date = datetime.strptime(date_str, '%Y-%m-%d').date()
            else:
                date = today

            if period == 'month':
                start_date = date.replace(day=1)
                _, last_day = monthrange(date.year, date.month)
                end_date = date.replace(day=last_day)
                period_name = f"{start_date.strftime('%B')} {start_date.year}"
            elif period == 'quarter':
                # Chorakni aniqlash
                quarter = (date.month - 1) // 3 + 1
                start_month = (quarter - 1) * 3 + 1
                end_month = quarter * 3

                start_date = date.replace(month=start_month, day=1)
                end_date = date.replace(month=end_month, day=1)
                end_date = (end_date + relativedelta(months=1) - timedelta(days=1))
                period_name = f"{quarter}-chorak {date.year}"
            else:  # year
                start_date = date.replace(month=1, day=1)
                end_date = date.replace(month=12, day=31)
                period_name = str(date.year)

            # Faqat OrderGroup orqali guruhga bog'langan buyurtmalarni olish
            order_groups = OrderGroup.objects.filter(
                order__branch_id=branch_id,
                order__start_date__lte=end_date,
                order__end_date__gte=start_date
            ).select_related('order', 'group', 'submodel').all()

            # Unikal guruhlar ro'yxati
            group_ids = order_groups.values_list('group_id', flat=True).distinct()
            groups = Group.objects.filter(id__in=group_ids).select_related('department').all()

            # Natijalar uchun konteyner
            result = {
                "period": {
                    "name": period_name,
                    "type": period,
                    "start_date": start_date.strftime('%Y-%m-%d'),
                    "end_date": end_date.strftime('%Y-%m-%d')
                },
                "efficiency_analysis": {
                    "groups": [],
                    "total": {
                        "current_employees": 0,
                        "required_employees": 0,
                        "additional_needed": 0,
                        "total_production": 0,
                        "plan": 0,
                        "efficiency": 0
                    }
                },
                "problem_areas": {
                    "below_plan_groups": [],
                    "understaffed_groups": [],
                    "overstaffed_groups": [],
                    "critical_issues": []
                },
                "productivity_trends": {
                    "monthly": [],
                    "group_comparison": []
                },
                "recommended_actions": []
            }

            # Oylik trend ma'lumotlarini olish (so'nggi 12 oy)
            monthly_trend_data = []
            trend_end_date = today
            trend_start_date = trend_end_date - relativedelta(months=11)

            current_date = trend_start_date.replace(day=1)
            while current_date <= trend_end_date:
                month_start = current_date
                month_end = (current_date + relativedelta(months=1) - timedelta(days=1))

                monthly_production = SewigOutputs.objects.filter(
                    order_submodel__order_model__order__branch_id=branch_id,
                    created_at__date__range=(month_start, month_end)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                monthly_trend_data.append({
                    "month": month_start.strftime('%B %Y'),
                    "production": monthly_production
                })

                current_date = current_date + relativedelta(months=1)

            # Groupga bog'langan orderlar va submodellarni olish
            group_order_data = {}

            for order_group in order_groups:
                group_id = order_group.group_id

                if group_id not in group_order_data:
                    group_order_data[group_id] = {
                        'order_submodels': [],
                        'orders': set()
                    }

                group_order_data[group_id]['order_submodels'].append(order_group.submodel_id)
                group_order_data[group_id]['orders'].add(order_group.order_id)

            # Har bir guruh uchun ma'lumotlarni qayta ishlash
            total_efficiency = 0
            total_current_employees = 0
            total_required_employees = 0
            total_additional_needed = 0
            total_production = 0
            total_plan = 0

            # Guruhlarning qiyosiy trendsini olish uchun
            group_comparison_data = []

            for group in groups:
                # Guruh uchun asosiy ma'lumotlarni tayyorlash
                group_name = group.name

                # Ish vaqtini hisoblash
                dept = group.department
                start_time = dept.start_time
                end_time = dept.end_time
                break_time = dept.break_time

                start_minutes = start_time.hour * 60 + start_time.minute
                end_minutes = end_time.hour * 60 + end_time.minute
                work_minutes_per_day = end_minutes - start_minutes - break_time

                # Ushbu guruhga biriktirilgan OrderSubModel va Order larni olish
                if group.id in group_order_data:
                    assigned_submodels = group_order_data[group.id]['order_submodels']
                    order_ids = group_order_data[group.id]['orders']
                else:
                    assigned_submodels = []
                    order_ids = set()

                # Buyurtmalar bo'yicha jami quantity
                total_orders_quantity = Orders.objects.filter(
                    id__in=order_ids
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Har bir submodel uchun bir xodim bir kunda nechta tikishini hisoblash
                submodel_capacities = []
                for submodel_id in assigned_submodels:
                    # Tarifications modelidan har bir tartib uchun vaqt olish
                    tarifs = Tarifications.objects.filter(
                        tarification_category__submodel_id=submodel_id
                    )

                    # Bitta mahsulot uchun jami vaqt (sekund)
                    total_seconds = tarifs.aggregate(total=Coalesce(Sum('second'), 0, output_field=FloatField()))[
                                        'total'] or 0

                    # Sekundlarni minutlarga o'girish
                    total_minutes = total_seconds / 60

                    # Bir kunda bir xodim nechta tikishi mumkin
                    if total_minutes > 0:
                        units_per_day_per_employee = work_minutes_per_day / total_minutes
                    else:
                        units_per_day_per_employee = 0

                    submodel_capacities.append({
                        'submodel_id': submodel_id,
                        'total_minutes': total_minutes,
                        'units_per_day': units_per_day_per_employee
                    })

                # Agar submodellar bo'lmasa, default qiymat
                if not submodel_capacities:
                    avg_units_per_day = 0
                else:
                    # O'rtacha bir kunda bir xodim nechta tikishi mumkin
                    avg_units_per_day = sum(item['units_per_day'] for item in submodel_capacities) / len(
                        submodel_capacities)

                # O'rtacha xodimlar soni
                avg_employees = Attendance.objects.filter(
                    employee__group=group,
                    date__range=(start_date, end_date)
                ).exclude(status='ABSENT').values('date').annotate(
                    count=Count('id')
                ).aggregate(avg=Coalesce(Avg('count'), 0, output_field=FloatField()))['avg'] or 0

                # Haqiqiy xodimlar soni
                current_employees = Employees.objects.filter(
                    group=group,
                    status='ACTIVE'
                ).count()

                # Joriy davrdagi ish kunlari (taxminiy)
                days_in_period = (end_date - start_date).days + 1
                work_days_count = days_in_period * 5 // 7  # Taxminiy ish kunlari (5/7 nisbatida)

                # Ishlab chiqarish plani - xodimlar samaradorligi asosida
                production_capacity = round(avg_employees * avg_units_per_day * work_days_count)

                # Ishlab chiqarish plani - buyurtma hajmi asosida
                plan_by_orders = total_orders_quantity

                # Ikkala plan qiymatidan eng kichigini olish
                if plan_by_orders < production_capacity and plan_by_orders > 0:
                    plan = plan_by_orders
                else:
                    plan = production_capacity

                # Haqiqiy ishlab chiqarish
                actual_production = SewigOutputs.objects.filter(
                    order_submodel_id__in=assigned_submodels,
                    created_at__date__range=(start_date, end_date)
                ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                # Samaradorlik
                efficiency = (actual_production / plan * 100) if plan > 0 else 0

                # To'liq samaradorlik uchun kerak bo'lgan xodimlar soni
                if avg_units_per_day > 0 and work_days_count > 0:
                    required_daily_production = plan_by_orders / work_days_count
                    required_employees = required_daily_production / avg_units_per_day
                else:
                    required_employees = 0

                # Qo'shimcha talab qilinadigan xodimlar
                additional_employees_needed = max(0, round(required_employees - current_employees))

                # Muammolarni aniqlash
                issues = []
                staffing_status = "optimal"

                # Samaradorlik past bo'lsa
                if efficiency < 80:
                    issues.append(
                        f"Samaradorlik juda past ({round(efficiency, 1)}%). Jarayon optimallashtirilishi kerak.")

                # Xodimlar yetishmasa
                if additional_employees_needed > 0:
                    issues.append(f"Planni bajarish uchun {additional_employees_needed} ta qo'shimcha xodim kerak.")
                    staffing_status = "understaffed"

                # Xodimlar ko'p bo'lsa
                if current_employees > (required_employees * 1.2) and required_employees > 0:
                    excess_employees = round(current_employees - required_employees)
                    issues.append(f"Guruhda {excess_employees} ta ortiqcha xodim bor.")
                    staffing_status = "overstaffed"

                # Guruhning so'nggi uch oydagi trendini hisoblash
                trend_data = []
                for i in range(3):
                    month_end = end_date - relativedelta(months=i)
                    month_start = month_end.replace(day=1)
                    month_end = (month_start + relativedelta(months=1) - timedelta(days=1))

                    month_production = SewigOutputs.objects.filter(
                        order_submodel_id__in=assigned_submodels,
                        created_at__date__range=(month_start, month_end)
                    ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=FloatField()))['total'] or 0

                    trend_data.append({
                        "month": month_start.strftime('%B %Y'),
                        "production": month_production
                    })

                # Trend yo'nalishini aniqlash
                trend_direction = "stable"
                if len(trend_data) >= 2:
                    if trend_data[0]["production"] > trend_data[1]["production"] * 1.1:
                        trend_direction = "increasing"
                    elif trend_data[0]["production"] < trend_data[1]["production"] * 0.9:
                        trend_direction = "decreasing"

                # Guruh samaradorligi va muammolari ma'lumotlari
                group_data = {
                    "id": group.id,
                    "name": group_name,
                    "department": dept.name,
                    "productivity": {
                        "daily_capacity_per_employee": round(avg_units_per_day, 2),
                        "total_production": actual_production,
                        "plan": plan,
                        "efficiency": round(efficiency, 2)
                    },
                    "staffing": {
                        "current_employees": current_employees,
                        "required_employees": round(required_employees),
                        "additional_needed": additional_employees_needed,
                        "status": staffing_status
                    },
                    "issues": issues,
                    "trend": {
                        "data": trend_data,
                        "direction": trend_direction
                    }
                }

                # Guruhlar ma'lumotiga qo'shish
                result["efficiency_analysis"]["groups"].append(group_data)

                # Muammolar ro'yxatiga qo'shish
                if efficiency < 85:
                    result["problem_areas"]["below_plan_groups"].append({
                        "id": group.id,
                        "name": group_name,
                        "efficiency": round(efficiency, 2),
                        "issues": issues
                    })

                if staffing_status == "understaffed":
                    result["problem_areas"]["understaffed_groups"].append({
                        "id": group.id,
                        "name": group_name,
                        "current_employees": current_employees,
                        "required_employees": round(required_employees),
                        "additional_needed": additional_employees_needed
                    })

                if staffing_status == "overstaffed":
                    result["problem_areas"]["overstaffed_groups"].append({
                        "id": group.id,
                        "name": group_name,
                        "current_employees": current_employees,
                        "required_employees": round(required_employees),
                        "excess_employees": round(current_employees - required_employees)
                    })

                # Agar guruhda jiddiy muammolar bo'lsa
                if efficiency < 70 or additional_employees_needed > 3:
                    result["problem_areas"]["critical_issues"].append({
                        "id": group.id,
                        "name": group_name,
                        "efficiency": round(efficiency, 2),
                        "issues": issues,
                        "priority": "high" if efficiency < 60 else "medium"
                    })

                # Guruhlar qiyosi uchun ma'lumot
                group_comparison_data.append({
                    "id": group.id,
                    "name": group_name,
                    "production": actual_production,
                    "plan": plan,
                    "efficiency": round(efficiency, 2)
                })

                # Umumiy ma'lumotlarga qo'shish
                total_current_employees += current_employees
                total_required_employees += round(required_employees)
                total_additional_needed += additional_employees_needed
                total_production += actual_production
                total_plan += plan

                # Umumiy samaradorlikni hisoblash
            if total_plan > 0:
                total_efficiency = round((total_production / total_plan * 100), 2)
            else:
                total_efficiency = 0

                # Umumiy ma'lumotlarni yakunlash
            result["efficiency_analysis"]["total"] = {
                "current_employees": total_current_employees,
                "required_employees": total_required_employees,
                "additional_needed": total_additional_needed,
                "total_production": total_production,
                "plan": total_plan,
                "efficiency": total_efficiency
            }

            # Guruhlar qiyosini samaradorlik bo'yicha tartiblash
            group_comparison_data.sort(key=lambda x: x["efficiency"], reverse=True)
            result["productivity_trends"]["group_comparison"] = group_comparison_data

            # Oylik trendni qo'shish
            result["productivity_trends"]["monthly"] = monthly_trend_data

            # Tavsiya qilinadigan amallar
            if total_additional_needed > 0:
                result["recommended_actions"].append({
                    "action": "Xodimlar yollash",
                    "description": f"Umumiy samaradorlikni oshirish uchun {total_additional_needed} ta qo'shimcha xodim yollash kerak.",
                    "priority": "high" if total_efficiency < 80 else "medium"
                })

            if len(result["problem_areas"]["below_plan_groups"]) > 0:
                result["recommended_actions"].append({
                    "action": "Past samaradorlik guruhlarini tahlil qilish",
                    "description": f"{len(result['problem_areas']['below_plan_groups'])} ta guruh rejani bajara olmayapti. Texnologik jarayonlarni optimallashtirishni ko'rib chiqing.",
                    "priority": "high"
                })

            if len(result["problem_areas"]["overstaffed_groups"]) > 0:
                result["recommended_actions"].append({
                    "action": "Xodimlarni qayta taqsimlash",
                    "description": f"{len(result['problem_areas']['overstaffed_groups'])} ta guruhda ortiqcha xodimlar bor. Ularni understaffed guruhlarga o'tkazishni ko'rib chiqing.",
                    "priority": "medium"
                })

            # Samaradorlikni oshirish bo'yicha umumiy tavsiya
            if total_efficiency < 90:
                result["recommended_actions"].append({
                    "action": "Jarayonlarni optimallashtirish",
                    "description": "Ishlab chiqarish jarayonlarini optimallashtirib, xodimlar samaradorligini oshiring. Training va motivasiya dasturlarini joriy eting.",
                    "priority": "medium"
                })

            return ApiResponse.success(result)

        except Exception as e:
            import traceback
            return ApiResponse.error(message=str(e), details=traceback.format_exc(), status=400)