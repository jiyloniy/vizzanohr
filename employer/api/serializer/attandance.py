from datetime import datetime
from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from employer.models.models import Attendance, Employees
from employer.models.salary import Salary


class AttendanceSerializer(serializers.ModelSerializer):
    total_hours = serializers.FloatField(read_only=True)
    name = serializers.CharField(source='employee.name', read_only=True)
    type = serializers.CharField(source='employer.type', read_only=True)
    img = serializers.CharField(source='employer.img', read_only=True)
    group = serializers.CharField(source='employer.group.name', read_only=True)
    status = serializers.CharField(source='employer.status', read_only=True)

    class Meta:
        model = Attendance
        fields = [
            'id', 'employee', 'name', 'type', 'img', 'group', 'date', 'status',
            'check_in', 'check_out', 'status',
            'work_hours', 'overtime_hours', 'total_hours',
            'comment', 'created_at', 'updated_at'
        ]
        read_only_fields = ['work_hours', 'overtime_hours', 'status']

    def validate(self, data):
        employer_id = data.get('employee')
        if Employees.objects.filter(status='kicked', id=employer_id).exists():
            raise serializers.ValidationError(
                "Ishdan bushatilgan userlarni davomat qilish mumkin emas"
            )
        if 'check_out' in data and data['check_out'] < data['check_in']:
            raise serializers.ValidationError(
                "Chiqish vaqti kirish vaqtidan oldin bo'lishi mumkin emas"
            )
        return data

    def update(self, instance: Attendance, validated_data):
        try:
            with transaction.atomic():
                super().update(instance, validated_data)
                # for attr, value in validated_data.items():
                #     setattr(instance, attr, value)
                if validated_data['check_out']:

                    time_diff = instance.check_out - instance.check_in
                    total_minut = Decimal(str(time_diff.total_seconds() / 3600))
                    if instance.employee.type == 'aup':
                        worker_hourly = Decimal(str(instance.employee.aup_employees.working_hours))  # soatda
                        hourly_rate = Decimal(str(instance.employee.aup_employees.hourly_rate))  # soatbay ish haqqi
                        if worker_hourly < total_minut:  # qushimcha ishlagan vaqtni belgilash
                            instance.work_hours = worker_hourly
                            instance.overtime_hours = total_minut - worker_hourly
                        else:
                            instance.work_hours = worker_hourly
                            instance.overtime_hours = 0
                        amount = total_minut * hourly_rate
                        Salary.objects.update_or_create(
                            date=instance.check_in,
                            employee=instance.employee,
                            defaults={'amount': amount}
                        )
                    if instance.employee.type == 'simple':
                        if instance.employee.status == 'reserv':
                            salary = Decimal(
                                str(instance.employee.reserve_employees.starting_salary))  # reservni test davri uchun kelishilgan summasi
                            amount = total_minut * salary  # ishlagan summasi
                            # oddiy bir kunlik ishchini kunini hisoblash reserv uchun buni departmentdagi soatdan olinadi
                            start_time = instance.employee.department.start_time
                            end_time = instance.employee.department.end_time
                            # bularni datetimega ugurish
                            datetime1 = datetime.combine(datetime.today(), start_time)
                            datetime2 = datetime.combine(datetime.today(), end_time)
                            # soatga aylantirish
                            total = Decimal(str((datetime2 - datetime1).total_seconds() / 3600))

                            # ishchini bir kunlik ishlagan jami soatini biriktish

                            if total_minut > total:
                                instance.work_hours = total
                                instance.overtime_hours = total_minut - total
                            else:
                                instance.work_hours = total
                                instance.overtime_hours = 0

                            # if Salary.objects.filter(date=instance.check_in,
                            #                          employee=instance.employee).exists():
                            #     salary = Salary.objects.filter(date=instance.created_at,
                            #                                    employee=instance.employee).first()
                            #     salary.amount = amount
                            #     salary.save()
                            # else:
                            #     Salary.objects.create(
                            #         employee=instance.employee,
                            #         amount=amount,
                            #         date=instance.check_in
                            #     )
                            Salary.objects.update_or_create(
                                date=instance.check_in,
                                employee=instance.employee,
                                defaults={'amount': amount}
                            )
                        if instance.employee.status == 'working' and instance.employee.payment_type == 'hourly':
                            # kelishilgan vaqt ni olish
                            total = Decimal(str(instance.employee.simple_employees.working_hours))
                            # kelishilgan summa soatlarda.
                            salary_rate = Decimal(str(instance.employee.simple_employees.hourly_rate))
                            # kunlik ish haqi
                            amount = total_minut * salary
                            #  total minut = > birkunda ishchini ishlagan soati
                            # total  = > bir kunda ishlab berishi kerag bo'lgan  soat
                            if total_minut > total:
                                instance.work_hours = total
                                instance.overtime_hours = total_minut - total
                            else:
                                instance.work_hours = total
                                instance.overtime_hours = 0

                            # if Salary.objects.filter(date=instance.check_in,
                            #                          employee=instance.employee).exists():
                            #     salary = Salary.objects.filter(created_at=instance.created_at,
                            #                                    employee=instance.employee).first()
                            #     salary.amount = amount
                            #     salary.save()
                            # else:
                            #     Salary.objects.create(
                            #         employee=instance.employee,
                            #         amount=amount,
                            #         date=instance.check_in
                            #     )
                            Salary.objects.update_or_create(
                                date=instance.check_in,
                                employee=instance.employee,
                                defaults={'amount': amount}
                            )
                    instance.save()

            return instance
        except Exception as e:
            raise serializers.ValidationError({
                "detail": f"Davomat ma'lumotlarini yangilashda xatolik yuz berdi {e}"
            })


class AttendanceListSerializer(serializers.ModelSerializer):
    """Davomat ma'lumotlarini ko'rish uchun serializer"""

    employee_name = serializers.CharField(source='employee.name', read_only=True)
    employee_username = serializers.CharField(source='employee.user.username', read_only=True)
    department_name = serializers.CharField(source='employee.department.name', read_only=True)
    department_id = serializers.CharField(source='employee.department.id', read_only=True)
    group_name = serializers.CharField(source='employee.group.name', read_only=True)
    employee_birthday = serializers.DateField(source='employee.birthday', read_only=True)

    class Meta:
        model = Attendance
        fields = [
            'id',
            'employee_id',
            'employee_name',
            'employee_username',
            'department_name',
            'department_id',
            'group_name',
            'date',
            'employee_birthday',
            'status',
            'check_in',
            'check_out',
            'work_hours',
            'overtime_hours',
            'comment',
            'created_at', 'updated_at']
