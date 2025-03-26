from datetime import timedelta, datetime

from django.db.models import (
    Sum, Count, Avg, Q, Case, When
)
from django.db.models.fields import IntegerField, FloatField
from django.db.models.functions import Coalesce, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import OnlyCeo
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.models.mdoels2 import (
    Orders, Tarifications, OrderSubModels, SewigOutputs
)
from employer.models.models import (
    Departament, Group, Employees, Attendance
)


class ProductionDashboardView(APIView):
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]
    """
    Ishlab chiqarish bo'yicha qisqa to'liq ma'lumotlar ko'rsatiladi
    Kunlik, haftalik, oylik va yillik mahsulot hajmi va plan foizlari
    """

    def get(self, request):
        branch_id = request.branch_id
        period = request.GET.get('period', 'daily')  # daily, weekly, monthly, yearly
        date_str = request.GET.get('date', None)
        department_id = request.GET.get('department_id', None)
        group_id = request.GET.get('group_id', None)

        # Sanani tekshirish, agar ko'rsatilmagan bo'lsa bugungi kunni olish
        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else timezone.now().date()
        except ValueError:
            return ApiResponse.error(
                {"error": "Noto'g'ri sana formati. YYYY-MM-DD formatidan foydalaning"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Sana oralig'ini olish
        start_date, end_date = self._get_date_range(selected_date, period)

        # Filial bo'yicha departamentlarni olish
        department_query = Q(branch_id=branch_id)
        if department_id:
            department_query &= Q(id=department_id)

        departments = Departament.objects.filter(department_query).prefetch_related(
            'group_set'
        )

        # Asosiy natija strukturasi
        result = {
            "start_date": start_date,
            "end_date": end_date,
            "period": period,
            "departments": []
        }

        # Barcha kerakli ma'lumotlarni bir marta olish
        attendance_data = self._get_attendance_data(branch_id, start_date, end_date)
        production_data = self._get_production_data(branch_id, start_date, end_date)

        # Har bir departament bo'yicha ma'lumotlarni olish
        for department in departments:
            dept_data = self._get_department_data(
                department,
                start_date,
                end_date,
                period,
                attendance_data,
                production_data,
                group_id
            )
            if dept_data["groups"] or not group_id:  # Agar gruppa filtri yo'q yoki guruppalar bor bo'lsa
                result["departments"].append(dept_data)

        # Umumiy statistikani hisoblash
        result["overall"] = self._calculate_overall_stats(result["departments"])

        # Ishlab chiqarish trendini qo'shish
        result["trend"] = self._calculate_production_trend(branch_id, period, end_date)

        return ApiResponse.success(result, status=status.HTTP_200_OK)

    def _get_attendance_data(self, branch_id, start_date, end_date):
        """Davomat ma'lumotlarini bir marta olish"""
        # Filial bo'yicha barcha xodimlarning id raqamlarini olish
        employee_ids = Employees.objects.filter(branch_id=branch_id).values_list('id', flat=True)

        # Davomat ma'lumotlarini olish
        attendance_records = Attendance.objects.filter(
            employee_id__in=employee_ids,
            date__range=[start_date, end_date],
            status__in=['PRESENT', 'LATE', 'OVERTIME']
        ).values('employee__group_id', 'date').annotate(count=Count('id'))

        # Guruh va sana bo'yicha agregatsiya qilish
        attendance_by_group = {}
        for record in attendance_records:
            group_id = record['employee__group_id']
            if group_id not in attendance_by_group:
                attendance_by_group[group_id] = {}

            date_str = record['date'].strftime('%Y-%m-%d')
            attendance_by_group[group_id][date_str] = record['count']

        return attendance_by_group

    def _get_production_data(self, branch_id, start_date, end_date):
        """Ishlab chiqarish ma'lumotlarini bir marta olish"""
        # Faol buyurtmalarni olish
        active_orders = Orders.objects.filter(
            branch_id=branch_id,
            # start_date__lte=end_date,
            # end_date__gte=start_date
        ).all()

        # OrderSubModels idlarini olish
        submodel_ids = []
        for order in active_orders:
            for order_model in order.order_models.all():
                submodel_ids.extend(order_model.order_submmodel_order.values_list('id', flat=True))

        # Ishlab chiqarilgan miqdorlarni olish
        outputs = SewigOutputs.objects.filter(
            order_submodel_id__in=submodel_ids,
            created_at__date__range=[start_date, end_date]
        ).values('order_submodel_id').annotate(
            total_quantity=Sum('quantity')
        )

        # ID bo'yicha ma'lumotlarni olish
        production_by_submodel = {output['order_submodel_id']: output['total_quantity'] for output in outputs}

        return {
            'active_orders': active_orders,
            'production_by_submodel': production_by_submodel
        }

    def _get_department_data(self, department, start_date, end_date, period, attendance_data, production_data,
                             group_id=None):
        """Departament bo'yicha ishlab chiqarish ma'lumotlarini hisoblash"""
        dept_data = {
            "id": department.id,
            "name": department.name,
            "work_minutes_per_day": self._calculate_work_minutes(department),
            "groups": []
        }

        # Departamentdagi guruhlarni olish
        groups = department.group_set.all()
        if group_id:
            groups = groups.filter(id=group_id)

        total_plan = 0
        total_actual = 0

        for group in groups:
            group_data = self._get_group_data(
                group,
                start_date,
                end_date,
                period,
                attendance_data.get(group.id, {}),
                production_data
            )
            if group_data["orders"]:  # Agar buyurtmalar bo'lsa guruhni qo'shish
                dept_data["groups"].append(group_data)
                total_plan += group_data["plan"]
                total_actual += group_data["actual"]

        # Departament bo'yicha umumiy ma'lumotlar
        dept_data["plan_total"] = total_plan
        dept_data["actual_total"] = total_actual

        # Bajarilish foizini hisoblash
        if total_plan > 0:
            dept_data["completion_percentage"] = round((total_actual / total_plan) * 100, 2)
        else:
            dept_data["completion_percentage"] = 0

        return dept_data

    def _get_group_data(self, group, start_date, end_date, period, attendance_data, production_data):
        """Guruh bo'yicha ishlab chiqarish ma'lumotlarini hisoblash"""
        group_data = {
            "id": group.id,
            "name": group.name,
            "orders": []
        }

        # Guruhga biriktirilgan aktiv buyurtmalarni olish
        active_orders = Orders.objects.filter(
            ordergroup__group=group,
            start_date__lte=end_date,
            end_date__gte=start_date
        ).distinct()

        total_plan = 0
        total_actual = 0

        # Buyurtmalar bo'yicha ma'lumotlarni olish
        for order in active_orders:
            order_data = self._get_order_data(order, group, start_date, end_date, production_data)
            if order_data["submodels"]:  # Agar submodellar bo'lsa buyurtmani qo'shish
                group_data["orders"].append(order_data)
                total_plan += order_data["plan"]
                total_actual += order_data["actual"]

        group_data["plan"] = total_plan
        group_data["actual"] = total_actual

        # O'rtacha ishchilar sonini hisoblash
        days_in_range = (end_date - start_date).days + 1

        total_attendance = sum(attendance_data.values()) if attendance_data else 0

        if days_in_range > 0:
            avg_employees = round(total_attendance / days_in_range, 1)
        else:
            avg_employees = 0

        group_data["avg_employees"] = avg_employees

        # Bajarilish foizini hisoblash
        if total_plan > 0:
            group_data["completion_percentage"] = round((total_actual / total_plan) * 100, 2)
        else:
            group_data["completion_percentage"] = 0

        return group_data

    def _get_order_data(self, order, group, start_date, end_date, production_data):
        """Buyurtma bo'yicha ishlab chiqarish ma'lumotlarini hisoblash"""
        order_data = {
            "id": order.id,
            "name": order.name,
            "submodels": []
        }

        # Guruhga biriktirilgan submodellarni olish
        submodels = OrderSubModels.objects.filter(
            order_model__order=order,
            ordergroup__group=group
        ).distinct()

        total_plan = 0
        total_actual = 0

        for submodel in submodels:
            submodel_data = self._get_submodel_data(
                submodel,
                start_date,
                end_date,
                group,
                production_data['production_by_submodel'].get(submodel.id, 0)
            )
            order_data["submodels"].append(submodel_data)

            total_plan += submodel_data["plan"]
            total_actual += submodel_data["actual"]

        order_data["plan"] = total_plan
        order_data["actual"] = total_actual

        # Bajarilish foizini hisoblash
        if total_plan > 0:
            order_data["completion_percentage"] = round((total_actual / total_plan) * 100, 2)
        else:
            order_data["completion_percentage"] = 0

        return order_data

    def _get_submodel_data(self, submodel, start_date, end_date, group, actual_quantity):
        """Submodel bo'yicha ishlab chiqarish ma'lumotlarini hisoblash"""
        # Submodelga ketadigan o'rtacha vaqtni hisoblash
        avg_seconds_per_piece = self._calculate_avg_production_time(submodel)

        # Davrda necha kun borligini hisoblash
        days_in_period = (end_date - start_date).days + 1

        # Ish vaqti asosida kutilgan kunlik miqdorni hisoblash
        planned_quantity = self._calculate_planned_quantity(
            submodel, avg_seconds_per_piece, days_in_period, group
        )

        # Natijani qaytarish
        completion_percentage = round((actual_quantity / planned_quantity * 100), 2) if planned_quantity > 0 else 0

        return {
            "id": submodel.id,
            "name": f"{submodel.submodel.name}",
            "avg_seconds_per_piece": round(avg_seconds_per_piece, 2),
            "plan": planned_quantity,
            "actual": actual_quantity,
            "completion_percentage": completion_percentage
        }

    def _calculate_avg_production_time(self, submodel):
        """Submodel uchun o'rtacha ishlab chiqarish vaqtini hisoblash (sekundlarda)"""
        # Tarifikatsiyalar orqali o'rtacha vaqtni hisoblash
        tarifs = Tarifications.objects.filter(
            tarification_category__submodel=submodel
        )

        if tarifs.exists():
            avg_seconds = tarifs.aggregate(avg_seconds=Avg('second'))['avg_seconds']
            return avg_seconds or 0  # Agar null bo'lsa, standart 10 daqiqa

        return 0  # Agar tarifikatsiya mavjud bo'lmasa, standart 10 daqiqa (600 sekund)

    def _calculate_planned_quantity(self, submodel, avg_seconds_per_piece, days_in_period, group):
        """Rejadagi ishlab chiqarish miqdorini hisoblash"""
        # Departament ish daqiqalarini olish
        department = group.department
        work_minutes = self._calculate_work_minutes(department)

        # Guruhdagi o'rtacha ishchilar soni
        avg_employees = Employees.objects.filter(group=group).count()

        # Daqiqalarni sekundlarga o'girish
        work_seconds = work_minutes * 60

        # Bir ishchi bir kunda ishlab chiqarishi mumkin bo'lgan miqdor
        if avg_seconds_per_piece > 0:
            pieces_per_employee = work_seconds / avg_seconds_per_piece
        else:
            pieces_per_employee = 0

        # Ishchilar soni va kunlar soniga ko'paytirish
        planned_quantity = int(pieces_per_employee * avg_employees * days_in_period)

        return planned_quantity

    def _calculate_work_minutes(self, department):
        """Departament uchun kunlik ish daqiqalarini hisoblash"""
        # Ish vaqtini daqiqalarga aylantirish
        start_minutes = (department.start_time.hour * 60) + department.start_time.minute
        end_minutes = (department.end_time.hour * 60) + department.end_time.minute

        # Jami daqiqalarni hisoblash va tanaffus vaqtini ayirish
        work_minutes = end_minutes - start_minutes - department.break_time

        return work_minutes

    def _get_date_range(self, selected_date, period):
        """Davr asosida boshlanish va tugash sanalarini olish"""
        if period == 'daily':
            return selected_date, selected_date

        elif period == 'weekly':
            # Haftaning boshlanish kuni (dushanba)
            weekday = selected_date.weekday()
            start_date = selected_date - timedelta(days=weekday)
            end_date = start_date + timedelta(days=6)
            return start_date, end_date

        elif period == 'monthly':
            # Oyning birinchi kuni
            start_date = selected_date.replace(day=1)

            # Oyning oxirgi kuni
            if selected_date.month == 12:
                next_month = selected_date.replace(year=selected_date.year + 1, month=1, day=1)
            else:
                next_month = selected_date.replace(month=selected_date.month + 1, day=1)

            end_date = next_month - timedelta(days=1)
            return start_date, end_date

        elif period == 'yearly':
            # Yilning birinchi kuni
            start_date = selected_date.replace(month=1, day=1)
            # Yilning oxirgi kuni
            end_date = selected_date.replace(month=12, day=31)
            return start_date, end_date

        else:
            # Standart holat sifatida kunlik
            return selected_date, selected_date

    def _calculate_overall_stats(self, departments_data):
        """Barcha departamentlar bo'yicha umumiy statistikani hisoblash"""
        total_plan = sum(dept.get("plan_total", 0) for dept in departments_data)
        total_actual = sum(dept.get("actual_total", 0) for dept in departments_data)

        # Bajarilish foizini hisoblash
        completion_percentage = round((total_actual / total_plan * 100), 2) if total_plan > 0 else 0

        return {
            "plan_total": total_plan,
            "actual_total": total_actual,
            "completion_percentage": completion_percentage
        }

    def _calculate_production_trend(self, branch_id, period, end_date):
        """Ishlab chiqarish trendini hisoblash"""
        trend_data = []

        # Davr asosida boshlanish sanasi va qadam belgilash
        if period == 'daily':
            # So'nggi 7 kun uchun trend
            start_date = end_date - timedelta(days=6)
            date_ranges = self._generate_date_ranges(start_date, end_date, 'daily')
        elif period == 'weekly':
            # So'nggi 8 hafta uchun trend
            start_date = end_date - timedelta(weeks=7)
            date_ranges = self._generate_date_ranges(start_date, end_date, 'weekly')
        elif period == 'monthly':
            # So'nggi 6 oy uchun trend
            start_date = self._get_date_months_ago(end_date, 5)
            date_ranges = self._generate_date_ranges(start_date, end_date, 'monthly')
        else:  # yearly
            # So'nggi 5 yil uchun trend
            start_date = datetime(end_date.year - 4, 1, 1).date()
            date_ranges = self._generate_date_ranges(start_date, end_date, 'yearly')

        # Barcha sana oraliqlarining mahsulot ma'lumotlarini hisoblash
        for date_range, label in date_ranges:
            range_start, range_end = date_range

            # Mahsulot ma'lumotlarini olish
            outputs = SewigOutputs.objects.filter(
                order_submodel__order_model__order__branch_id=branch_id,
                created_at__date__range=[range_start, range_end]
            )

            # Haqiqiy miqdor
            actual = outputs.aggregate(total=Sum('quantity'))['total'] or 0

            # Reja miqdori
            plan = self._calculate_date_range_plan(branch_id, (range_start, range_end))

            # Bajarilish foizi
            completion_percentage = round((actual / plan * 100), 2) if plan > 0 else 0

            trend_data.append({
                "label": label,
                "actual": actual,
                "plan": plan,
                "percentage": completion_percentage
            })

        return trend_data

    def _generate_date_ranges(self, start_date, end_date, period):
        """Berilgan sana oralig'i uchun kerakli format bo'yicha sana oraliqlarini qaytaradi"""
        date_ranges = []

        if period == 'daily':
            current_date = start_date
            while current_date <= end_date:
                date_ranges.append(
                    ((current_date, current_date), current_date.strftime('%d.%m'))
                )
                current_date += timedelta(days=1)

        elif period == 'weekly':
            current_date = start_date
            while current_date <= end_date:
                week_end = min(current_date + timedelta(days=6), end_date)
                date_ranges.append(
                    ((current_date, week_end),
                     f"{current_date.strftime('%d.%m')}-{week_end.strftime('%d.%m')}")
                )
                current_date += timedelta(days=7)

        elif period == 'monthly':
            current_date = start_date.replace(day=1)  # Oyning birinchi kuni
            while current_date <= end_date:
                # Oyning oxirgi kunini hisoblash
                if current_date.month == 12:
                    next_month = current_date.replace(year=current_date.year + 1, month=1, day=1)
                else:
                    next_month = current_date.replace(month=current_date.month + 1, day=1)

                month_end = next_month - timedelta(days=1)
                month_end = min(month_end, end_date)  # Охирги sana bilan chegaralash

                date_ranges.append(
                    ((current_date, month_end), current_date.strftime('%m.%Y'))
                )

                # Keyingi oyga o'tish
                current_date = next_month

        else:  # yearly
            for year in range(start_date.year, end_date.year + 1):
                year_start = max(datetime(year, 1, 1).date(), start_date)
                year_end = min(datetime(year, 12, 31).date(), end_date)

                date_ranges.append(
                    ((year_start, year_end), str(year))
                )

        return date_ranges

    def _get_date_months_ago(self, date, months):
        """Berilgan sanadan n oy oldingi sanani hisoblash"""
        year = date.year
        month = date.month - months

        # Agar manfiy oy bo'lsa, yilni kamaytirish
        while month <= 0:
            month += 12
            year -= 1

        # Yangi sanani qaytarish
        return date.replace(year=year, month=month, day=1)

    def _calculate_date_range_plan(self, branch_id, date_range):
        """Ma'lum sana oralig'i uchun reja miqdorini hisoblash"""
        start_date, end_date = date_range
        days_in_range = (end_date - start_date).days + 1

        # Sana oralig'ida faol guruhlarni olish
        active_groups = Group.objects.filter(
            ordergroup__order__branch_id=branch_id,
            ordergroup__order__start_date__lte=end_date,
            ordergroup__order__end_date__gte=start_date
        ).distinct().select_related('department')

        total_plan = 0

        # Har bir guruh uchun rejani hisoblash
        for group in active_groups:
            # Guruhga biriktirilgan submodellarni olish
            submodels = OrderSubModels.objects.filter(
                ordergroup__group=group,
                order_model__order__start_date__lte=end_date,
                order_model__order__end_date__gte=start_date,
                order_model__order__branch_id=branch_id
            ).distinct()

            # Har bir submodel uchun rejani hisoblash
            for submodel in submodels:
                avg_seconds = self._calculate_avg_production_time(submodel)
                group_plan = self._calculate_planned_quantity(
                    submodel, avg_seconds, days_in_range, group
                )
                total_plan += group_plan

        return total_plan


class SimpleProductionStatsView(APIView):
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]
    """
    Soddalashtirilgan ishlab chiqarish statistikasi
    - Samaradorlik va muammoli joylarni ko'rsatuvchi asosiy ko'rsatkichlar
    - Resurs tahlili va tavsiyalar
    """

    def get(self, request):
        # Asosiy filterlar
        branch_id = request.branch_id
        period = request.GET.get('period', 'monthly')  # daily, weekly, monthly, yearly
        date_str = request.GET.get('date')

        # Sana va vaqt oralig'ini aniqlash
        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else timezone.now().date()
        except ValueError:
            return ApiResponse.error(
                "Noto'g'ri sana formati. YYYY-MM-DD formatidan foydalaning",
                status=status.HTTP_400_BAD_REQUEST
            )

        start_date, end_date = self._get_date_range(selected_date, period)
        days_in_period = (end_date - start_date).days + 1

        # Statistika natijasi
        result = {
            "period_info": {
                "start_date": start_date,
                "end_date": end_date,
                "period": period
            },
            "umumiy_korsatkichlar": self._get_overall_metrics(branch_id, start_date, end_date, days_in_period),
            "eng_yaxshilar": self._get_best_performers(branch_id, start_date, end_date),
            "muammolar": self._get_critical_issues(branch_id, start_date, end_date),
            "resurs_tahlili": self._get_resource_analysis(branch_id, start_date, end_date),
            "trend_tahlil": self._get_trend_analysis(branch_id, start_date, end_date, period)
        }

        return ApiResponse.success(result, status=status.HTTP_200_OK)

    def _get_overall_metrics(self, branch_id, start_date, end_date, days_in_period):
        """Umumiy ishlab chiqarish ko'rsatkichlari"""
        # Ishlab chiqarilgan mahsulot
        outputs = SewigOutputs.objects.filter(
            order_submodel__order_model__order__branch_id=branch_id,
            created_at__date__range=[start_date, end_date]
        )

        total_output = outputs.aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

        # Plan hisoblash
        total_plan = self._calculate_total_plan(branch_id, start_date, end_date)

        # Bajarilish foizi
        completion_rate = (total_output / total_plan * 100) if total_plan > 0 else 0

        # Solishtirish - o'tgan davr bilan
        previous_start_date, previous_end_date = self._get_previous_period(start_date, end_date)

        previous_output = SewigOutputs.objects.filter(
            order_submodel__order_model__order__branch_id=branch_id,
            created_at__date__range=[previous_start_date, previous_end_date]
        ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

        # O'sish yoki kamayish foizi
        growth_rate = 0
        if previous_output > 0:
            growth_rate = ((total_output - previous_output) / previous_output) * 100

        return {
            "jami_ishlab_chiqarilgan": total_output,
            "reja": int(total_plan),
            "bajarilish_foizi": round(completion_rate, 1),
            "otgan_davrga_nisbatan": round(growth_rate, 1),
            "status": "Yaxshi" if completion_rate >= 90 else "O'rta" if completion_rate >= 70 else "Past",
            "aktiv_buyurtmalar": Orders.objects.filter(
                branch_id=branch_id,
                start_date__lte=end_date,
                end_date__gte=start_date
            ).count()
        }

    def _get_best_performers(self, branch_id, start_date, end_date):
        """Eng yaxshi ko'rsatkichlarga ega bo'lgan bo'linmalar"""
        # Eng yaxshi departament
        departments = Departament.objects.filter(branch_id=branch_id)

        best_department = None
        best_dept_efficiency = 0

        for dept in departments:
            dept_output = SewigOutputs.objects.filter(
                order_submodel__ordergroup__group__department=dept,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            dept_plan = self._calculate_department_plan(dept.id, start_date, end_date)

            if dept_plan > 0:
                efficiency = (dept_output / dept_plan) * 100
                if efficiency > best_dept_efficiency:
                    best_dept_efficiency = efficiency
                    best_department = {
                        "id": dept.id,
                        "name": dept.name,
                        "bajarilish_foizi": round(efficiency, 1),
                        "jami_ishlab_chiqarilgan": dept_output,
                        "xodimlar_soni": Employees.objects.filter(department=dept, status='ACTIVE').count()
                    }

        # Eng yaxshi guruh
        groups = Group.objects.filter(department__branch_id=branch_id)

        best_group = None
        best_group_efficiency = 0

        for group in groups:
            group_output = SewigOutputs.objects.filter(
                order_submodel__ordergroup__group=group,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            group_plan = self._calculate_group_plan(group.id, start_date, end_date)

            if group_plan > 0:
                efficiency = (group_output / group_plan) * 100
                if efficiency > best_group_efficiency:
                    best_group_efficiency = efficiency
                    best_group = {
                        "id": group.id,
                        "name": group.name,
                        "department": group.department.name,
                        "bajarilish_foizi": round(efficiency, 1),
                        "jami_ishlab_chiqarilgan": group_output,
                        "xodimlar_soni": Employees.objects.filter(group=group, status='ACTIVE').count()
                    }

        # Eng ko'p ishlab chiqarilgan mahsulot turi
        submodels = OrderSubModels.objects.filter(
            order_model__order__branch_id=branch_id,
            order_model__order__start_date__lte=end_date,
            order_model__order__end_date__gte=start_date
        )

        best_submodel = None
        most_produced = 0

        for submodel in submodels:
            output = SewigOutputs.objects.filter(
                order_submodel=submodel,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            if output > most_produced:
                most_produced = output
                best_submodel = {
                    "id": submodel.id,
                    "name": submodel.submodel.name if hasattr(submodel,
                                                              'submodel') and submodel.submodel else "Unknown",
                    "order_name": submodel.order_model.order.name if hasattr(submodel, 'order_model') and hasattr(
                        submodel.order_model, 'order') else "Unknown",
                    "jami_ishlab_chiqarilgan": output
                }

        return {
            "eng_yaxshi_departament": best_department,
            "eng_yaxshi_guruh": best_group,
            "eng_kop_ishlab_chiqarilgan": best_submodel
        }

    def _get_critical_issues(self, branch_id, start_date, end_date):
        """Muhim muammolar va kritik joylar"""
        # Eng past samaradorlikdagi guruh
        groups = Group.objects.filter(department__branch_id=branch_id)

        worst_group = None
        worst_group_efficiency = 100

        for group in groups:
            group_output = SewigOutputs.objects.filter(
                order_submodel__ordergroup__group=group,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            group_plan = self._calculate_group_plan(group.id, start_date, end_date)

            if group_plan > 0:
                efficiency = (group_output / group_plan) * 100
                if efficiency < worst_group_efficiency and group_output > 0:  # 0 ishlab chiqarilganlarni olmaslik
                    worst_group_efficiency = efficiency
                    worst_group = {
                        "id": group.id,
                        "name": group.name,
                        "department": group.department.name,
                        "bajarilish_foizi": round(efficiency, 1),
                        "jami_ishlab_chiqarilgan": group_output,
                        "xodimlar_soni": Employees.objects.filter(group=group, status='ACTIVE').count(),
                        "kerakli_xodimlar": self._calculate_required_employees(group, group_output, group_plan)
                    }

        # Eng kechikayotgan buyurtma
        orders = Orders.objects.filter(
            branch_id=branch_id,
            start_date__lte=end_date,
            end_date__gte=start_date
        )

        most_delayed_order = None
        biggest_delay = 0

        for order in orders:
            output = SewigOutputs.objects.filter(
                order_submodel__order_model__order=order,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            if order.quantity > 0:
                completion_rate = (output / order.quantity) * 100

                # Vaqt bo'yicha progress
                if order.start_date and order.end_date:
                    total_days = (order.end_date.date() - order.start_date.date()).days
                    elapsed_days = (timezone.now().date() - order.start_date.date()).days

                    if total_days > 0 and elapsed_days > 0:
                        time_progress = (elapsed_days / total_days) * 100
                        delay = time_progress - completion_rate

                        if delay > biggest_delay:
                            biggest_delay = delay
                            most_delayed_order = {
                                "id": order.id,
                                "name": order.name,
                                "buyurtmachi": order.contragent.name if hasattr(order,
                                                                                'contragent') and order.contragent else "Unknown",
                                "bajarilish_foizi": round(completion_rate, 1),
                                "kechikish": round(delay, 1),
                                "tugatish_sanasi": order.end_date
                            }

        return {
            "eng_past_guruh": worst_group,
            "eng_kechikkan_buyurtma": most_delayed_order
        }

    def _get_resource_analysis(self, branch_id, start_date, end_date):
        """Resurs tahlili va tavsiyalar"""
        # Xodimlar yetishmasligi bo'yicha tahlil
        departments = Departament.objects.filter(branch_id=branch_id)

        departments_needing_employees = []

        for dept in departments:
            dept_output = SewigOutputs.objects.filter(
                order_submodel__ordergroup__group__department=dept,
                created_at__date__range=[start_date, end_date]
            ).aggregate(total=Coalesce(Sum('quantity'), 0, output_field=IntegerField()))['total'] or 0

            dept_plan = self._calculate_department_plan(dept.id, start_date, end_date)

            if dept_plan > 0:
                efficiency = (dept_output / dept_plan) * 100
                current_employees = Employees.objects.filter(department=dept, status='ACTIVE').count()

                # Agar samaradorlik past bo'lsa, qo'shimcha xodimlar kerak
                if efficiency < 85:  # 85% dan past bo'lsa
                    missing_efficiency = 100 - efficiency
                    additional_employees = int(current_employees * (missing_efficiency / 100))

                    if additional_employees > 0:
                        departments_needing_employees.append({
                            "department": dept.name,
                            "bajarilish_foizi": round(efficiency, 1),
                            "mavjud_xodimlar": current_employees,
                            "qoshimcha_kerak": additional_employees
                        })

        # Davomat muammolari bo'yicha tahlil
        attendance_issues = []

        groups = Group.objects.filter(department__branch_id=branch_id)

        for group in groups:
            # Guruhdagi xodimlar
            employees = Employees.objects.filter(group=group, status='ACTIVE')

            if employees.exists():
                # Davomat statistikasi
                attendance_rate = Attendance.objects.filter(
                    employee__in=employees,
                    date__range=[start_date, end_date]
                ).aggregate(
                    total=Count('id'),
                    present=Count(Case(When(status__in=['PRESENT', 'LATE', 'OVERTIME'], then=1)))
                )

                if attendance_rate['total'] > 0:
                    attendance_percent = (attendance_rate['present'] / attendance_rate['total']) * 100

                    # Agar davomat 90% dan past bo'lsa
                    if attendance_percent < 90:
                        attendance_issues.append({
                            "guruh": group.name,
                            "department": group.department.name,
                            "davomat_foizi": round(attendance_percent, 1),
                            "xodimlar_soni": employees.count()
                        })

        return {
            "qoshimcha_xodimlar_kerak": departments_needing_employees,
            "davomat_muammolari": attendance_issues
        }

    def _get_trend_analysis(self, branch_id, start_date, end_date, period):
        """Ishlab chiqarish trend tahlili"""
        # Ishlab chiqarish dinamikasi
        if period == 'daily':
            # Kunlik ma'lumotlar uchun so'nggi 7 kun
            trend_start = end_date - timedelta(days=6)
            truncator = TruncDate('created_at')
            format_pattern = '%d.%m'
        elif period == 'weekly':
            # Haftalik ma'lumotlar uchun so'nggi 4 hafta
            trend_start = end_date - timedelta(weeks=3)
            truncator = TruncWeek('created_at')
            format_pattern = '%U-hafta'
        elif period == 'monthly':
            # Oylik ma'lumotlar uchun so'nggi 6 oy
            trend_start = self._get_date_months_ago(end_date, 5)
            truncator = TruncMonth('created_at')
            format_pattern = '%m.%Y'
        else:  # yearly
            # Yillik ma'lumotlar uchun so'nggi 3 yil
            trend_start = datetime(end_date.year - 2, 1, 1).date()
            truncator = TruncMonth('created_at')  # Yil uchun ham oylik ko'rinishda
            format_pattern = '%Y'

        # Ishlab chiqarish trendi
        production_trend = SewigOutputs.objects.filter(
            order_submodel__order_model__order__branch_id=branch_id,
            created_at__date__range=[trend_start, end_date]
        ).annotate(
            period_date=truncator
        ).values('period_date').annotate(
            total=Sum('quantity')
        ).order_by('period_date')

        trend_data = []
        for entry in production_trend:
            if entry['period_date']:
                trend_data.append({
                    "sana": entry['period_date'].strftime(format_pattern),
                    "miqdor": entry['total']
                })

        # Trendni tahlil qilish (o'sish yoki kamayish)
        trend_analysis = "Barqaror"  # Default
        if len(trend_data) >= 2:
            first_half = trend_data[:len(trend_data) // 2]
            second_half = trend_data[len(trend_data) // 2:]

            first_half_avg = sum(item['miqdor'] for item in first_half) / len(first_half) if first_half else 0
            second_half_avg = sum(item['miqdor'] for item in second_half) / len(second_half) if second_half else 0

            if second_half_avg > first_half_avg * 1.1:  # 10% dan ko'p o'sish
                trend_analysis = "O'sish"
            elif second_half_avg < first_half_avg * 0.9:  # 10% dan ko'p kamayish
                trend_analysis = "Kamayish"

        return {
            "trend": trend_data,
            "tahlil": trend_analysis
        }

    def _calculate_total_plan(self, branch_id, start_date, end_date):
        """Umumiy ishlab chiqarish rejasini hisoblash"""
        departments = Departament.objects.filter(branch_id=branch_id)

        total_plan = 0
        for dept in departments:
            dept_plan = self._calculate_department_plan(dept.id, start_date, end_date)
            total_plan += dept_plan

        return total_plan

    def _calculate_department_plan(self, department_id, start_date, end_date):
        """Departament uchun ishlab chiqarish rejasini hisoblash"""
        groups = Group.objects.filter(department_id=department_id)

        dept_plan = 0
        for group in groups:
            group_plan = self._calculate_group_plan(group.id, start_date, end_date)
            dept_plan += group_plan

        return dept_plan

    def _calculate_group_plan(self, group_id, start_date, end_date):
        """Guruh uchun ishlab chiqarish rejasini hisoblash"""
        try:
            group = Group.objects.get(id=group_id)
        except Group.DoesNotExist:
            return 0

        days_in_range = (end_date - start_date).days + 1

        # Guruhga tegishli submodellarni olish
        submodels = OrderSubModels.objects.filter(
            ordergroup__group_id=group_id,
            order_model__order__start_date__lte=end_date,
            order_model__order__end_date__gte=start_date
        )

        group_plan = 0
        for submodel in submodels:
            # O'rtacha ishlab chiqarish vaqti
            avg_seconds = Tarifications.objects.filter(
                tarification_category__submodel=submodel
            ).aggregate(
                avg_seconds=Coalesce(Avg('second'), 600, output_field=IntegerField())  # Default 10 daqiqa
            )['avg_seconds'] or 600

            # Departament ish vaqti
            work_minutes = self._calculate_work_minutes(group.department)
            work_seconds = work_minutes * 60

            # Ishchilar soni
            employees_count = Employees.objects.filter(
                group=group,
                status='ACTIVE'
            ).count() or 1  # Kamida 1 xodim

            # Kunlik ishlab chiqarish quvvati
            daily_capacity = (work_seconds / avg_seconds) * employees_count

            # Submodel uchun plan
            submodel_plan = daily_capacity * days_in_range
            group_plan += submodel_plan

        return group_plan

    def _calculate_required_employees(self, group, actual_output, target_plan):
        """Rejani bajarish uchun kerak bo'lgan qo'shimcha xodimlar sonini hisoblash"""
        current_employees = Employees.objects.filter(
            group=group,
            status='ACTIVE'
        ).count() or 1  # Kamida 1 xodim

        if actual_output == 0 or target_plan == 0:
            return 0

        # Hozirgi samaradorlik
        current_efficiency = (actual_output / target_plan)

        # 100% samaradorlik uchun kerak bo'lgan xodimlar
        if current_efficiency > 0:
            required_employees = int(current_employees / current_efficiency)
            additional_employees = required_employees - current_employees
            return max(0, additional_employees)  # Manfiy bo'lmasligi kerak

        return 0

    def _calculate_work_minutes(self, department):
        """Departament kunlik ish vaqtini daqiqalarda hisoblash"""
        try:
            # Ish vaqtini daqiqalarga aylantirish
            start_minutes = (department.start_time.hour * 60) + department.start_time.minute
            end_minutes = (department.end_time.hour * 60) + department.end_time.minute

            # Tanaffus vaqtini ayirish
            work_minutes = end_minutes - start_minutes - (department.break_time or 0)
            return max(0, work_minutes)  # Manfiy bo'lmasligi kerak
        except (AttributeError, TypeError):
            return 480  # Default 8 soat (480 daqiqa)

    def _get_date_range(self, selected_date, period):
        """Davr asosida boshlanish va tugash sanalarini olish"""
        if period == 'daily':
            return selected_date, selected_date

        elif period == 'weekly':
            # Haftaning boshlanish kuni (dushanba)
            weekday = selected_date.weekday()
            start_date = selected_date - timedelta(days=weekday)
            end_date = start_date + timedelta(days=6)
            return start_date, end_date

        elif period == 'monthly':
            # Oyning birinchi kuni
            start_date = selected_date.replace(day=1)

            # Oyning oxirgi kuni
            if selected_date.month == 12:
                next_month = selected_date.replace(year=selected_date.year + 1, month=1, day=1)
            else:
                next_month = selected_date.replace(month=selected_date.month + 1, day=1)

            end_date = next_month - timedelta(days=1)
            return start_date, end_date

        elif period == 'yearly':
            # Yilning birinchi kuni
            start_date = selected_date.replace(month=1, day=1)
            # Yilning oxirgi kuni
            end_date = selected_date.replace(month=12, day=31)
            return start_date, end_date

        else:
            # Standart holat sifatida kunlik
            return selected_date, selected_date

    def _get_previous_period(self, start_date, end_date):
        """O'tgan davrni olish"""
        days = (end_date - start_date).days + 1
        previous_end_date = start_date - timedelta(days=1)
        previous_start_date = previous_end_date - timedelta(days=days - 1)
        return previous_start_date, previous_end_date

    def _get_date_months_ago(self, date, months):
        """Berilgan sanadan n oy oldingi sanani hisoblash"""
        year = date.year
        month = date.month - months

        # Agar manfiy oy bo'lsa, yilni kamaytirish
        while month <= 0:
            month += 12
            year -= 1

        # Yangi sanani qaytarish
        return date.replace(year=year, month=month, day=1)


class ProductionPlanView(APIView):
    permission_classes = [OnlyCeo]
    authentication_classes = [PHPJWTAuthentication]
    """
    Ishlab chiqarish rejasi va bajarilish ko'rsatkichlari.
    Kunlik, haftalik, oylik va yillik ko'rsatkichlarni taqdim etadi.
    """

    def get(self, request):
        branch_id = request.branch_id
        period = request.GET.get('period', 'weekly')  # kunlik, haftalik, oylik, yillik
        date_str = request.GET.get('date', None)
        department_id = request.GET.get('department_id', None)

        # Sanani tekshirish
        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else timezone.now().date()
        except ValueError:
            return ApiResponse.error(
                {"error": "Noto'g'ri sana formati. YYYY-MM-DD formatidan foydalaning"},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Sana oralig'ini olish
        start_date, end_date = self._get_date_range(selected_date, period)

        # Filtrlar yaratish
        dept_filter = Q(branch_id=branch_id)
        if department_id:
            dept_filter &= Q(id=department_id)

        departments = Departament.objects.filter(dept_filter)

        # Umumiy natija strukturasi
        result = {
            "davr_malumotlari": {
                "boshlanish_sanasi": start_date,
                "tugash_sanasi": end_date,
                "davr_turi": period
            },
            "guruhlar_boyicha": [],
            "umumiy_malumotlar": {},
            "eng_yaxshi_guruh": {},
            "qoshimcha_xodimlar_kerak": []
        }

        total_plan = 0
        total_actual = 0
        groups_data = []

        # Barcha guruhlar bo'yicha ma'lumotlarni yig'ish
        all_groups = Group.objects.filter(department__in=departments)

        for group in all_groups:
            # Guruh ma'lumotlarini olish
            group_data = self._get_group_data(group, start_date, end_date)
            groups_data.append(group_data)

            # Umumiy ma'lumotlarni yig'ish
            total_plan += group_data["plan"]
            total_actual += group_data["actual"]

        # Guruhlarga ma'lumotlarni joylash
        result["guruhlar_boyicha"] = sorted(groups_data, key=lambda x: x["bajarilish_foizi"], reverse=True)

        # Umumiy ma'lumotlar
        if total_plan > 0:
            completion_rate = (total_actual / total_plan) * 100
        else:
            completion_rate = 0

        result["umumiy_malumotlar"] = {
            "jami_ishlab_chiqarilgan": total_actual,
            "reja": round(total_plan),
            "bajarilish_foizi": round(completion_rate, 1),
            "kunlik_ortacha": round(total_actual / ((end_date - start_date).days + 1), 1),
            "ishchilar_soni": Employees.objects.filter(branch_id=branch_id, status='ACTIVE').count()
        }

        # Eng yaxshi guruh
        if groups_data:
            best_group = max(groups_data, key=lambda x: x["bajarilish_foizi"])
            result["eng_yaxshi_guruh"] = best_group

        # Qo'shimcha xodim kerak bo'lgan guruhlar
        for group_data in groups_data:
            if group_data["bajarilish_foizi"] < 80 and group_data["plan"] > 0:
                # Qo'shimcha xodimlar sonini hisoblash
                current_employees = group_data["ishchilar_soni"]
                target_efficiency = 100  # 100% ga chiqarish uchun
                current_efficiency = group_data["bajarilish_foizi"]

                if current_efficiency > 0:
                    additional_employees = int(
                        current_employees * (target_efficiency - current_efficiency) / current_efficiency)

                    if additional_employees > 0:
                        result["qoshimcha_xodimlar_kerak"].append({
                            "guruh_id": group_data["id"],
                            "guruh_nomi": group_data["nomi"],
                            "department": group_data["department"],
                            "hozirgi_foiz": round(current_efficiency, 1),
                            "hozirgi_ishchilar": current_employees,
                            "qoshimcha_kerak": additional_employees
                        })

        return ApiResponse.success(result, status=status.HTTP_200_OK)

    def _get_group_data(self, group, start_date, end_date):
        """Guruh bo'yicha ishlab chiqarish ma'lumotlarini olish"""
        # Guruhga biriktirilgan submodellarni olish
        submodels = OrderSubModels.objects.filter(
            ordergroup__group=group,
            order_model__order__start_date__lte=end_date,
            order_model__order__end_date__gte=start_date
        ).distinct()

        # Rejani hisoblash
        plan = self._calculate_group_plan(group, start_date, end_date)

        # Haqiqiy ishlab chiqarilgan miqdor
        actual = SewigOutputs.objects.filter(
            order_submodel__in=submodels,
            created_at__date__range=[start_date, end_date]
        ).aggregate(total=Coalesce(Sum('quantity'), 0,output_field=FloatField()))['total']

        # Ishchilar soni
        employee_count = Employees.objects.filter(group=group, status='ACTIVE').count()

        # Bajarilish foizi
        if plan > 0:
            completion_rate = (actual / plan) * 100
        else:
            completion_rate = 0

        # Kunlik ma'lumotlar
        daily_outputs = []
        current_date = start_date
        while current_date <= end_date:
            day_output = SewigOutputs.objects.filter(
                order_submodel__in=submodels,
                created_at__date=current_date
            ).aggregate(total=Coalesce(Sum('quantity'), 0,output_field=FloatField()))['total']

            # Faqat ish kunlari uchun plan (dushanba-shanba)
            daily_plan = plan / ((end_date - start_date).days + 1)

            # Agar yakshanba bo'lsa, plan nolga teng
            if current_date.weekday() == 6:  # 6 = yakshanba
                daily_plan = 0

            daily_outputs.append({
                "sana": current_date.strftime('%d.%m'),
                "hafta_kuni": self._get_weekday_name(current_date.weekday()),
                "miqdor": day_output,
                "plan": round(daily_plan)
            })

            current_date += timedelta(days=1)

        return {
            "id": group.id,
            "nomi": group.name,
            "department": group.department.name,
            "plan": plan,
            "actual": actual,
            "bajarilish_foizi": round(completion_rate, 1),
            "ishchilar_soni": employee_count,
            "kunlik": daily_outputs
        }

    def _calculate_group_plan(self, group, start_date, end_date):
        """Guruh uchun ishlab chiqarish rejasini hisoblash"""
        days_in_range = (end_date - start_date).days + 1

        # Ish kunlari sonini hisoblash (yakshanbasiz)
        workdays = 0
        current_date = start_date
        while current_date <= end_date:
            if current_date.weekday() != 6:  # 6 = yakshanba
                workdays += 1
            current_date += timedelta(days=1)

        # Departamentning kun davomidagi ish vaqti (daqiqalarda)
        work_minutes = self._calculate_work_minutes(group.department)
        work_seconds = work_minutes * 60

        # Ishchilar soni
        employees_count = max(1, Employees.objects.filter(group=group, status='ACTIVE').count())

        # Guruhga biriktirilgan submodellarni olish
        submodels = OrderSubModels.objects.filter(
            ordergroup__group=group,
            order_model__order__start_date__lte=end_date,
            order_model__order__end_date__gte=start_date
        ).distinct()

        if not submodels.exists():
            return 0

        # O'rtacha ishlab chiqarish vaqti (sekundlarda)
        avg_seconds = Tarifications.objects.filter(
            tarification_category__submodel__in=submodels
        ).aggregate(avg=Coalesce(Avg('second'), 600,output_field=FloatField()))['avg'] or 600

        # Bir ishchi bir kunda ishlab chiqarishi mumkin bo'lgan o'rtacha miqdor
        if avg_seconds > 0:
            pieces_per_employee = work_seconds / avg_seconds
        else:
            pieces_per_employee = 0

        # Guruh rejasi
        group_plan = pieces_per_employee * employees_count * workdays

        return group_plan

    def _calculate_work_minutes(self, department):
        """Departament kunlik ish vaqtini daqiqalarda hisoblash"""
        if not department or not hasattr(department, 'start_time') or not hasattr(department, 'end_time'):
            return 480  # Default 8 soat

        # Ish vaqtini daqiqalarga aylantirish
        start_minutes = (department.start_time.hour * 60) + department.start_time.minute
        end_minutes = (department.end_time.hour * 60) + department.end_time.minute

        # Tanaffus vaqtini ayirish
        break_time = department.break_time or 0
        work_minutes = end_minutes - start_minutes - break_time

        return max(1, work_minutes)  # Noldan katta bo'lishi kerak

    def _get_date_range(self, selected_date, period):
        """Davr asosida boshlanish va tugash sanalarini olish"""
        if period == 'daily':
            return selected_date, selected_date

        elif period == 'weekly':
            # Haftaning boshlanish kuni (dushanba)
            weekday = selected_date.weekday()
            start_date = selected_date - timedelta(days=weekday)
            end_date = start_date + timedelta(days=6)
            return start_date, end_date

        elif period == 'monthly':
            # Oyning birinchi kuni
            start_date = selected_date.replace(day=1)

            # Oyning oxirgi kuni
            if selected_date.month == 12:
                next_month = selected_date.replace(year=selected_date.year + 1, month=1, day=1)
            else:
                next_month = selected_date.replace(month=selected_date.month + 1, day=1)

            end_date = next_month - timedelta(days=1)
            return start_date, end_date

        elif period == 'yearly':
            # Yilning birinchi kuni
            start_date = selected_date.replace(month=1, day=1)
            # Yilning oxirgi kuni
            end_date = selected_date.replace(month=12, day=31)
            return start_date, end_date

        else:
            # Standart holat sifatida kunlik
            return selected_date, selected_date

    def _get_weekday_name(self, weekday):
        """Hafta kuni raqamiga mos nomni qaytarish"""
        weekdays = {
            0: 'Dushanba',
            1: 'Seshanba',
            2: 'Chorshanba',
            3: 'Payshanba',
            4: 'Juma',
            5: 'Shanba',
            6: 'Yakshanba'
        }
        return weekdays.get(weekday, '')