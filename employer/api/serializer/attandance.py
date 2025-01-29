from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from employer.models.models import Attendance
from employer.models.salary import Salary


class AttendanceSerializer(serializers.ModelSerializer):
    total_hours = serializers.FloatField(read_only=True)
    employee_name = serializers.CharField(source='employee.name', read_only=True)

    class Meta:
        model = Attendance
        fields = [
            'id', 'employee', 'employee_name', 'date',
            'check_in', 'check_out', 'status',
            'work_hours', 'overtime_hours', 'total_hours',
            'comment', 'created_at', 'updated_at'
        ]
        read_only_fields = ['work_hours', 'overtime_hours', 'status']

    def validate(self, data):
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
                        woker_hourly = instance.employee.aup_employees.working_hours  # soatda
                        hourly_rate = instance.employee.aup_employees.hourly_rate  # soatbay ish haqqi
                        if woker_hourly < total_minut:  # qushimcha ishlagan vaqtni belgilash
                            instance.work_hours = total_minut
                            instance.overtime_hours = total_minut - woker_hourly
                        if Salary.objects.filter(created_at=instance.check_in,
                                                 employee=instance.employee).exists():
                            salary = Salary.objects.filter(created_at=instance.created_at,
                                                           employee=instance.employee).first()
                            salary.amount = total_minut * hourly_rate
                            salary.save()
                        else:
                            Salary.objects.create(
                                employee=instance.employee,
                                amount=total_minut * hourly_rate,
                                date=instance.check_in
                            )
                    if instance.employee.type == 'simple':
                        if instance.employee.status == 'reserv':
                            salary = instance.employee.reserve_employees.starting_salary
                            total_hours




        except Exception as e:
            raise serializers.ValidationError(f"Error updating employee: {str(e)}")
