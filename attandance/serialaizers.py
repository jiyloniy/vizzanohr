from django.db.transaction import atomic
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from user.models import User, Role
from user.utils import hash_password, create_user
from .models import Attendances, Employees, Group, Branch
from rest_framework import serializers
from .models import Employees


class UserRoleSerializer(serializers.Serializer):
    username = serializers.CharField(default=None)
    role = serializers.CharField(source='role.name', allow_null=True)


class EmployeeListSerializer(serializers.ModelSerializer):
    group = serializers.CharField(source='group.name', allow_null=True)
    user = UserRoleSerializer(default=None)
    img = serializers.SerializerMethodField()

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'group', 'user',
            'payment_type', 'salary', 'hiring_date',
            'status', 'img', 'address',
            'passport_number', 'comment'
        ]

    def get_img(self, obj):
        return str(obj.img) if obj.img else None

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # None ga tekshirish
        for field in self.fields:
            if field not in data:
                data[field] = None
        return data

class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ['name']


class GroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = Group
        fields = '__all__'


class EmlpyerSerializer(ModelSerializer):
    group = serializers.PrimaryKeyRelatedField(
        queryset=Group.objects.all(),
        required=False,
        allow_null=True
    )
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
        allow_null=True
    )
    username = serializers.CharField(required=False, write_only=True)
    password = serializers.CharField(required=False, write_only=True)
    role_data = RoleSerializer(read_only=True)
    role = serializers.IntegerField(write_only=True, required=True)
    hiring_date = serializers.DateField(
        required=True,
        format="%Y-%m-%d"
    )
    branch_id = serializers.IntegerField(write_only=True, required=True)

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'group', 'user',
            'payment_type', 'salary', 'hiring_date',
            'status', 'img', 'address', 'passport_number',
            'username', 'password', 'role', 'role_data', 'comment', 'branch_id'
        ]
        extra_kwargs = {
            'hiring_date': {'required': True},
            'salary': {'required': False},

        }

    def validate(self, data):
        # print(data)
        if data['payment_type'] == 'monthly' and ('salary' not in data or data['salary'] <= 0):
            raise serializers.ValidationError(
                {'salary': 'Salary is required for monthly payment type'}
            )
        if 'payment_type' in data and data['payment_type'] not in ['monthly', 'cash']:
            raise serializers.ValidationError("Invalid payment type")

        if 'status' in data and data['status'] not in ['pending', 'working', 'kicked']:
            raise serializers.ValidationError("Invalid employee status")
        if User.objects.filter(username=data['username']).exists():
            raise serializers.ValidationError(
                detail='Bunday username mavjud! Iltimos boshqa kiriting!'
            )
        if Employees.objects.filter(phone=data['phone']).exists():
            raise serializers.ValidationError(
                detail='Bu raqam mavjud! Iltimos boshqa kiriting! '
            )
        if Employees.objects.filter(passport_number=data['passport_number']).exists():
            raise serializers.ValidationError(
                detail='Bu passport raqam mavjud! Iltimos boshqa kiriting! '
            )
        if 'branch_id' not in data:
            raise serializers.ValidationError("Branch is required")

        return data

    def create(self, validated_data):
        try:
            with atomic():
                # Extract user-related data
                username = validated_data.pop('username')
                password = validated_data.pop('password')
                role = validated_data.pop('role')
                branch = validated_data.pop('branch_id')

                if username and password and role:
                    user = create_user(username, password, role)

                group = validated_data.pop('group', None)
                validated_data['user'] = user
                validated_data['branch_id'] = branch  # Add branch to employee data

                employee = Employees.objects.create(**validated_data)

                if group:
                    employee.group = group
                    employee.save()

                return employee
        except Exception as e:
            raise serializers.ValidationError(str(e))


from django.utils.timezone import now


class AttendanceCheckInSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = Attendances
        fields = ['employee_id', 'check_in']

    def create(self, validated_data):
        date = now().date()
        validated_data['date'] = date
        # print(validated_data)
        employee_id = validated_data.pop('employee_id')
        try:
            employee = Employees.objects.get(id=employee_id)
        except Employees.DoesNotExist:
            raise serializers.ValidationError({"employee_id": "Employee not found."})

        attendance = Attendances.objects.create(employee=employee, **validated_data)
        return attendance


class AttendanceCheckOutSerializer(serializers.ModelSerializer):
    employee_id = serializers.IntegerField(write_only=True)

    class Meta:
        model = Attendances
        fields = ['employee_id', 'check_out']

    def create(self, validated_data):
        date = now().date()
        validated_data['date'] = date
        check_out = validated_data.pop('check_out')
        employee_id = validated_data.pop('employee_id')
        try:
            attendance = Attendances.objects.get(employee_id=employee_id, date=date)
            attendance.check_out = check_out
            attendance.save()
            return attendance
        except Attendances.DoesNotExist:
            raise serializers.ValidationError({"Attendances": "Attendances not found."})


class EmployeePartialUpdateSerializer(EmlpyerSerializer):
    """
    PATCH uchun alohida serializer.
    Faqat kerakli maydonlarni yangilash uchun ishlatiladi.
    """

    def validate(self, data):
        # print(data)
        # Faqat mavjud bo'lgan maydonlarni tekshirish
        payment_type = data.get('payment_type', None)
        salary = data.get('salary', None)
        status = data.get('status', None)
        username = data.get('username', None)
        phone = data.get('phone', None)
        passport_number = data.get('passport_number', None)
        password = data.get('password', None)
        img = data.get('img', None)
        if img:
            # Maksimal hajmni tekshirish (2 MB)
            max_size = 20 * 1024 * 1024  # 2 MB
            if img.size > max_size:
                raise serializers.ValidationError(
                    {
                        'non_field_errors': f"Rasm hajmi 20 MB dan oshmasligi kerak. Yuklangan rasm hajmi: {img.size / 1024:.2f} KB"}
                )

            # Rasm formati (JPEG yoki PNG)
            valid_content_types = ['image/jpeg', 'image/png']
            if img.content_type not in valid_content_types:
                raise serializers.ValidationError(
                    {'non_field_errors': "Faqat JPEG yoki PNG formatidagi rasmlar qabul qilinadi."}
                )

        if password and len(password) < 6:
            raise serializers.ValidationError(
                {'non_field_errors': 'Password 6 tadan kam bo`lishi mumkin emas!'}
            )
        if payment_type and payment_type not in ['monthly', 'cash']:
            raise serializers.ValidationError({"payment_type": "Invalid payment type"})

        if payment_type == 'monthly' and (not salary or salary <= 0):
            raise serializers.ValidationError(
                {'non_field_errors': "Salary must be provided and greater than 0 for monthly payment type"})

        if status and status not in ['pending', 'working', 'kicked']:
            raise serializers.ValidationError({'non_field_errors': "Invalid employee status"})

        if username and User.objects.filter(username=username).exists():
            raise serializers.ValidationError({'non_field_errors': "Bunday username mavjud! Iltimos boshqa kiriting!"})

        if phone and Employees.objects.filter(phone=phone).exists():
            raise serializers.ValidationError({'non_field_errors': "Bunday raqam mavjud! Iltimos boshqa kiriting!"})

        if passport_number and Employees.objects.filter(passport_number=passport_number).exists():
            raise serializers.ValidationError(
                {'non_field_errors': 'Bunday passport raqam mavjud! Iltimos boshqa kiriting!'})

        return data

    def update(self, instance, validated_data):
        # print(validated_data)
        try:
            with atomic():
                # Foydalanuvchi ma'lumotlarini yangilash kerak bo'lsa
                username = validated_data.pop('username', None)
                password = validated_data.pop('password', None)
                role = validated_data.pop('role', None)

                if username or password or role:
                    if instance.user:
                        if username:
                            instance.user.username = username
                        if password:
                            instance.user.password = hash_password(password)
                        if role:
                            instance.user.role_id = role
                        instance.user.save()

                # Groupni alohida yangilash
                group = validated_data.pop('group', None)

                if group:
                    instance.group = group
                if group is None:
                    instance.group = None
                # Faqat yuborilgan maydonlarni yangilash
                # print(validated_data)
                for attr, value in validated_data.items():
                    setattr(instance, attr, value)

                instance.save()
                return instance
        except Exception as e:
            raise serializers.ValidationError(f"Error updating employee partially: {str(e)}")
