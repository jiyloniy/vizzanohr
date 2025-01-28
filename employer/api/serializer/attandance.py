from rest_framework import serializers

from employer.models.models import Attendance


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