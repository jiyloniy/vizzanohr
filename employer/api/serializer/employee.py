from django.db.transaction import atomic
from rest_framework import serializers
from rest_framework.serializers import ModelSerializer

from employer.api.constants import EmployerStatus, ReserveStatus, EmployerType, PymentType
from employer.api.utilits.usercreate import hash_password, create_user
from employer.models.models import ReserveEmpolyer, SimpleEmployee, Employees, AUPEmployee
from user.models import User, Role


class UserRoleSerializer(serializers.Serializer):
    username = serializers.CharField(default=None)
    role = serializers.CharField(source='role.name', allow_null=True)
    role_id = serializers.CharField(source='role.id', allow_null=True)
    description = serializers.CharField(source='role.description', allow_null=True)


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ['name', 'description']


class ReserveEmpolyerSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReserveEmpolyer
        fields = '__all__'


class SimpleEmployeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = SimpleEmployee
        fields = '__all__'


class AUPEmployeeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AUPEmployee
        fields = '__all__'


class EmployeeListSerializer(serializers.ModelSerializer):
    reserv_employees = serializers.SerializerMethodField()
    simple_employees = serializers.SerializerMethodField()
    aup_employees = serializers.SerializerMethodField()
    group = serializers.CharField(source='group.name', allow_null=True)
    user = UserRoleSerializer(default=None)
    group_id = serializers.CharField(source='group.id', allow_null=True)
    department_id = serializers.CharField(source='department.id', allow_null=True)
    img = serializers.SerializerMethodField()
    branch = serializers.CharField(source='branch.name', allow_null=True)
    department = serializers.CharField(source='department.name', allow_null=True)
    hiring_date = serializers.DateTimeField(read_only=True, format="%Y-%m-%d")
    birthday = serializers.DateField(read_only=True, format="%Y-%m-%d")

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'group', 'department', 'branch', 'group_id', 'department_id',
            'user', 'type', 'payment_type', 'hiring_date', 'status', 'birthday',
            'img', 'address', 'passport_number', 'passport_code', 'comment', 'reserv_employees', 'simple_employees',
            'aup_employees'
        ]
        depth = 1

    def get_img(self, obj: Employees):
        return str(obj.img.url) if obj.img else None

    def get_reserv_employees(self, obj: Employees):
        reserv = ReserveEmpolyer.objects.filter(employee=obj).first()
        return ReserveEmpolyerSerializer(reserv).data

    def get_simple_employees(self, obj: Employees):
        simple = SimpleEmployee.objects.filter(employee=obj).first()
        return SimpleEmployeeSerializer(simple).data

    def get_aup_employees(self, obj: Employees):
        aup = AUPEmployee.objects.filter(employee=obj).first()
        return AUPEmployeeSerializer(aup).data


class EmployeeListSerializer5(serializers.ModelSerializer):
    group = serializers.CharField(source='group.name', allow_null=True)
    user = UserRoleSerializer(default=None)
    group_id = serializers.CharField(source='group.id', allow_null=True)
    department_id = serializers.CharField(source='department.id', allow_null=True)
    img = serializers.SerializerMethodField()
    branch = serializers.CharField(source='branch.name', allow_null=True)
    department = serializers.CharField(source='department.name', allow_null=True)
    hiring_date = serializers.DateTimeField(read_only=True, format="%Y-%m-%d")
    birthday = serializers.DateField(allow_null=True, read_only=True, format="%Y-%m-%d")

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'birthday', 'group', 'department', 'branch', 'group_id', 'department_id',
            'user', 'type', 'payment_type', 'hiring_date', 'status',
            'img', 'address', 'passport_number', 'passport_code', 'comment'
        ]
        depth = 1

    def get_img(self, obj: Employees):
        return str(obj.img.url) if obj.img else None


class EmployeeListSerializer2(serializers.ModelSerializer):
    reserv_employees = serializers.SerializerMethodField()
    simple_employees = serializers.SerializerMethodField()
    group = serializers.CharField(source='group.name', allow_null=True)
    group_id = serializers.CharField(source='group.id', allow_null=True)
    user = UserRoleSerializer(default=None)
    img = serializers.SerializerMethodField()
    branch = serializers.CharField(source='branch.name', allow_null=True)
    department = serializers.CharField(source='department.name', allow_null=True)
    department_id = serializers.CharField(source='department.id', allow_null=True)
    hiring_date = serializers.DateTimeField(read_only=True, format="%Y-%m-%d")
    birthday = serializers.DateField(allow_null=True, read_only=True)

    def get_reserv_employees(self, obj: Employees):
        reserv = ReserveEmpolyer.objects.filter(employee=obj).first()
        return ReserveEmpolyerSerializer(reserv).data

    def get_simple_employees(self, obj: Employees):
        simple = SimpleEmployee.objects.filter(employee=obj).first()
        return SimpleEmployeeSerializer(simple).data

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'birthday', 'phone', 'group', 'department', 'branch', 'department_id', 'group_id',
            'user', 'type', 'payment_type', 'hiring_date', 'status',
            'img', 'address', 'passport_number', 'comment', 'reserv_employees', 'simple_employees', 'passport_code'
        ]
        depth = 1

    def get_img(self, obj):
        return str(obj.img.url) if obj.img else None


class EmlpyerSerializer(ModelSerializer):
    group = serializers.IntegerField(allow_null=True, required=False)
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
        allow_null=True
    )

    role_data = RoleSerializer(read_only=True)
    role = serializers.IntegerField(write_only=True, required=True)
    hiring_date = serializers.DateTimeField(required=True)
    branch_id = serializers.IntegerField(write_only=True, required=True)
    start_date = serializers.DateTimeField(required=False)
    end_date = serializers.DateTimeField(required=False)
    starting_salary = serializers.DecimalField(allow_null=True, decimal_places=2, max_digits=10, required=False)
    reserve_status = serializers.CharField(required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True)
    position = serializers.CharField(required=False, allow_blank=True)
    hourly_rate = serializers.DecimalField(required=False, allow_null=True, decimal_places=2, max_digits=10)
    working_hours = serializers.DecimalField(required=False, allow_null=True, decimal_places=2, max_digits=10)
    type = serializers.CharField(required=False, allow_blank=True)
    birthday = serializers.CharField(required=False, allow_blank=True)
    department_id = serializers.IntegerField(required=True, allow_null=True)

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'group', 'user', 'type',
            'payment_type', 'hiring_date', 'status', 'img',
            'address', 'passport_number', 'role', 'role_data', 'comment', 'branch_id',
            'start_date', 'end_date', 'starting_salary', 'birthday',
            'reserve_status', 'position', 'passport_code',
            'hourly_rate', 'working_hours', 'department_id'
        ]

    def validate(self, data):
        print('valiidated_data', data)
        passport_number = data.get('passport_number')
        phone = data.get('phone')
        if len(phone) < 12:
            raise serializers.ValidationError({"phone": "telefon raqam 12 tadan ham bumasin "})
        img = data.get('img')

        if passport_number and Employees.objects.filter(passport_number=passport_number).exists():
            raise serializers.ValidationError({"passport_number": "Passport number already exists"})

        if img:
            max_size = 20 * 1024 * 1024  # 20MB
            if img.size > max_size:
                raise serializers.ValidationError(
                    {"img": f"Image size must not exceed 20MB. Current size: {img.size / 1024:.2f}KB"})

            valid_content_types = ['image/jpeg', 'image/png', 'image/webp', 'image/pneg', 'image/jpg']
            if img.content_type not in valid_content_types:
                raise serializers.ValidationError({"img": "Only JPEG or PNG images are allowed"})

        employee_type = data.get('type')
        print(employee_type, 'employee_type')
        payment_type = data.get('payment_type')
        status = data.get('status')

        if status == EmployerStatus.RESERVE:
            if employee_type == EmployerType.AUP:
                raise serializers.ValidationError({"type": "AUP employees cannot be in reserve status"})

            required_reserve_fields = ['start_date', 'end_date', 'starting_salary']
            missing_fields = [field for field in required_reserve_fields if field not in data]
            if missing_fields:
                raise serializers.ValidationError({
                    "missing_fields": f"Fields required for reserve status: {', '.join(missing_fields)}"
                })

        if employee_type == EmployerType.AUP:
            if payment_type != PymentType.HOURLY:
                raise serializers.ValidationError({"payment_type": "AUP employees must have hourly payment type"})

            required_aup_fields = ['position', 'hourly_rate', 'working_hours']
            missing_fields = [field for field in required_aup_fields if not data.get(field)]
            if missing_fields:
                raise serializers.ValidationError({
                    "missing_fields": f"Fields required for AUP: {', '.join(missing_fields)}"
                })

        if employee_type == EmployerType.SIMPLE:
            if payment_type == PymentType.HOURLY:
                required_simple_fields = ['position', 'hourly_rate', 'working_hours']
                missing_fields = [field for field in required_simple_fields if not data.get(field)]
                if missing_fields:
                    raise serializers.ValidationError({
                        "missing_fields": f"Fields required for hourly SIMPLE employee: {', '.join(missing_fields)}"
                    })

        return data

    def create(self, validated_data):
        try:
            with atomic():
                password = validated_data.pop('phone')
                role = validated_data.pop('role')
                branch = validated_data.pop('branch_id')
                employee_type = validated_data.get('type')
                payment_type = validated_data.get('payment_type')

                user = create_user(password, role, branch)
                validated_data['user'] = user
                validated_data['branch_id'] = branch
                position = validated_data.pop('position', None)
                hourly_rate = validated_data.pop('hourly_rate', None)
                working_hours = validated_data.pop('working_hours', None)

                employee = Employees.objects.create(
                    user=user,
                    status=validated_data.get('status', EmployerStatus.RESERVE),
                    type=employee_type,
                    birthday=validated_data.get('birthday'),
                    payment_type=payment_type,
                    name=validated_data.get('name'),
                    phone=password,
                    img=validated_data.get('img', None),
                    hiring_date=validated_data.get('hiring_date'),
                    address=validated_data.get('address', None),
                    passport_number=validated_data.get('passport_number'),
                    passport_code=validated_data.get('passport_code'),
                    comment=validated_data.get('comment'),
                    department_id=validated_data.get('department_id'),
                    group_id=validated_data.get('group', None),
                    branch_id=branch
                )
                print(3)
                employee_id = employee.id
                if employee.type == 'aup':
                    print(employee.id)
                    AUPEmployee.objects.create(
                        employee_id=employee_id,
                        position=position,
                        hourly_rate=hourly_rate,
                        working_hours=working_hours,
                    )
                print(2)
                if employee.status == 'reserv':
                    ReserveEmpolyer.objects.create(
                        employee=employee,
                        start_date=validated_data.get('start_date'),
                        end_date=validated_data.get('end_date'),
                        starting_salary=validated_data.get('starting_salary'),
                        status=validated_data.get('reserv_status', ReserveStatus.TRAINING),
                        comment=validated_data.get('comment')
                    )
                print(1)
                if employee.type == 'simple' and employee.payment_type == 'hourly':
                    SimpleEmployee.objects.create(
                        employee=employee,
                        position=position,
                        hourly_rate=float(hourly_rate),
                        working_hours=working_hours,
                    )

                return employee

        except Exception as e:
            raise serializers.ValidationError(str(e))


class EmployeePartialUpdateSerializer(serializers.ModelSerializer):
    group = serializers.IntegerField(allow_null=True, required=False)
    group_id = serializers.IntegerField(allow_null=True, required=False)
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        required=False,
        allow_null=True
    )

    role_data = RoleSerializer(read_only=True)
    role = serializers.IntegerField(write_only=True, required=False)
    hiring_date = serializers.DateTimeField(required=False)
    branch_id = serializers.IntegerField(write_only=True, required=False)
    start_date = serializers.DateTimeField(required=False)
    end_date = serializers.DateTimeField(required=False)
    starting_salary = serializers.DecimalField(allow_null=True, decimal_places=2, max_digits=10, required=False)
    reserve_status = serializers.CharField(required=False, allow_blank=True)
    comment = serializers.CharField(required=False, allow_blank=True)
    position = serializers.CharField(required=False, allow_blank=True)
    hourly_rate = serializers.DecimalField(required=False, allow_null=True, decimal_places=2, max_digits=10)
    working_hours = serializers.DecimalField(required=False, allow_null=True, decimal_places=2, max_digits=10)
    type = serializers.CharField(required=False, allow_blank=True)
    department_id = serializers.IntegerField(required=False, allow_null=True)
    birthday = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = Employees
        fields = [
            'id', 'name', 'phone', 'group', 'user', 'type',
            'payment_type', 'hiring_date', 'status', 'img',
            'address', 'passport_number', 'role', 'role_data', 'comment', 'branch_id',
            'start_date', 'end_date', 'starting_salary',
            'reserve_status', 'position', 'passport_code',
            'hourly_rate', 'working_hours', 'department_id', 'group_id',
            'birthday'
        ]

    def validate_phone(self, value):
        """Validate phone number"""
        if value and len(value) < 12:
            raise serializers.ValidationError("telefon raqam 12 tadan kam bo'lmasin")
        return value

    def validate_img(self, value):
        """Validate image file"""
        if value:
            max_size = 20 * 1024 * 1024  # 20MB
            if value.size > max_size:
                raise serializers.ValidationError(
                    f"Image size must not exceed 20MB. Current size: {value.size / 1024:.2f}KB")

            valid_content_types = ['image/jpeg', 'image/png', 'image/webp', 'image/pneg', 'image/jpg']
            if value.content_type not in valid_content_types:
                raise serializers.ValidationError("Only JPEG or PNG images are allowed")
        return value

    def validate_passport_number(self, value):
        """Validate passport number"""
        if value:
            # Check if passport exists for other employees
            exists = Employees.objects.exclude(id=self.instance.id) \
                .filter(passport_number=value) \
                .exists()
            if exists:
                raise serializers.ValidationError("Passport number already exists")
        return value

    def validate(self, data):
        instance = self.instance
        new_type = data.get('type', instance.type)
        new_status = data.get('status', instance.status)
        new_payment_type = data.get('payment_type', instance.payment_type)

        # Validate type change
        if new_type != instance.type:
            self._validate_type_change(new_type, new_status, new_payment_type, data)

        # Validate status change
        if new_status != instance.status:
            self._validate_status_change(new_status, new_type, data)

        # Validate payment type change
        if new_payment_type != instance.payment_type:
            self._validate_payment_type_change(new_type, new_payment_type, data)

        return data

    def _validate_type_change(self, new_type, new_status, new_payment_type, data):
        """Validate employee type change"""
        if new_type == EmployerType.AUP:
            # Check if trying to set AUP type with reserve status
            if new_status == EmployerStatus.RESERVE:
                raise serializers.ValidationError({
                    "type": "AUP employees cannot be in reserve status"
                })

            # Check required fields for AUP
            required_fields = ['position', 'hourly_rate', 'working_hours']
            missing_fields = [field for field in required_fields if not data.get(field)]

            if missing_fields:
                raise serializers.ValidationError({
                    "missing_fields": f"Fields required for AUP: {', '.join(missing_fields)}"
                })

            # Ensure payment type is hourly
            if new_payment_type != PymentType.HOURLY:
                raise serializers.ValidationError({
                    "payment_type": "AUP employees must have hourly payment type"
                })

        elif new_type == EmployerType.SIMPLE:
            if new_payment_type == PymentType.HOURLY:
                required_fields = ['position', 'hourly_rate', 'working_hours']
                missing_fields = [field for field in required_fields if not data.get(field)]

                if missing_fields:
                    raise serializers.ValidationError({
                        "missing_fields": f"Fields required for hourly SIMPLE employee: {', '.join(missing_fields)}"
                    })

    def _validate_status_change(self, new_status, new_type, data):
        """Validate employee status change"""
        if new_status == EmployerStatus.RESERVE:
            # Check if employee type is compatible with reserve status
            if new_type == EmployerType.AUP:
                raise serializers.ValidationError({
                    "status": "AUP employees cannot be in reserve status"
                })

            # Validate required fields for reserve status
            required_fields = ['start_date', 'end_date', 'starting_salary']
            missing_fields = [field for field in required_fields if field not in data]

            if missing_fields:
                raise serializers.ValidationError({
                    "missing_fields": f"Fields required for reserve status: {', '.join(missing_fields)}"
                })

            # Validate dates
            if data.get('start_date') and data.get('end_date'):
                if data['start_date'] >= data['end_date']:
                    raise serializers.ValidationError({
                        "dates": "End date must be after start date"
                    })

    def _validate_payment_type_change(self, new_type, new_payment_type, data):
        """Validate payment type change"""
        if new_type == EmployerType.AUP and new_payment_type != PymentType.HOURLY:
            raise serializers.ValidationError({
                "payment_type": "AUP employees must have hourly payment type"
            })

        if new_payment_type == PymentType.HOURLY:
            required_fields = ['position', 'hourly_rate', 'working_hours']
            missing_fields = [field for field in required_fields if not data.get(field)]

            if missing_fields:
                raise serializers.ValidationError({
                    "missing_fields": f"Fields required for hourly payment: {', '.join(missing_fields)}"
                })

    def update(self, instance, validated_data):
        try:
            with atomic():
                old_type = instance.type
                new_type = validated_data.get('type', old_type)
                new_status = validated_data.get('status')
                group = validated_data.pop('group_id', None)
                phone = validated_data.get('phone', None)
                password = validated_data.get('password', None)
                if any(key in validated_data for key in ['password', 'role']):
                    self._update_user(instance, validated_data)

                if old_type != new_type:
                    self._handle_type_transition(instance, old_type, new_type, validated_data)
                if old_type == 'aup' and new_type == 'aup':
                    self._handle_type_transition(instance, old_type, new_type, validated_data)
                if old_type == 'simple' and new_type == 'simple':
                    self._handle_type_transition(instance, old_type, new_type, validated_data)

                if new_status and instance.status != new_status:
                    self._handle_status_change(instance, new_status, validated_data)

                for attr, value in validated_data.items():
                    if attr not in ['username', 'password', 'role', 'position', 'hourly_rate', 'working_hours']:
                        setattr(instance, attr, value)

                if group:
                    instance.group_id = group
                else:
                    instance.group_id = None
                if phone:
                    instance.phone = phone
                if password:
                    instance.phone = password

                instance.save()
                return instance

        except Exception as e:
            raise serializers.ValidationError(f"Error updating employee: {str(e)}")

    def _update_user(self, instance, validated_data):
        if instance.user:
            if 'username' in validated_data:
                instance.user.username = validated_data.pop('username')
            if 'password' in validated_data:
                instance.user.password = hash_password(validated_data.pop('password'))
            if 'phone' in validated_data:
                instance.user.password = hash_password(validated_data.get('phone'))
            if 'role' in validated_data:
                instance.user.role_id = validated_data.pop('role')
            instance.user.save()

    def _handle_type_transition(self, instance, old_type, new_type, validated_data):
        if old_type == 'aup' and new_type == 'simple':
            AUPEmployee.objects.filter(employee=instance).delete()
            if validated_data.get('payment_type') == PymentType.HOURLY:
                SimpleEmployee.objects.create(
                    employee=instance,
                    position=validated_data.get('position'),
                    hourly_rate=validated_data.get('hourly_rate'),
                    working_hours=validated_data.get('working_hours')
                )
        elif old_type == 'simple' and new_type == 'aup':
            SimpleEmployee.objects.filter(employee=instance).delete()
            AUPEmployee.objects.create(
                employee=instance,
                position=validated_data['position'],
                hourly_rate=validated_data['hourly_rate'],
                working_hours=validated_data['working_hours']
            )
        elif old_type == 'aup' and new_type == 'aup':
            aup = AUPEmployee.objects.filter(employee=instance).first()
            aup.employee = instance
            aup.position = validated_data.get('position', aup.position)
            aup.hourly_rate = validated_data.get('hourly_rate', aup.hourly_rate)
            aup.working_hours = validated_data.get('working_hours', aup.working_hours)
            aup.save()
        elif old_type == 'simple' and new_type == 'simple' and instance.payment_type == 'piece_work' and validated_data.get(
                'payment_type') == PymentType.HOURLY:
            print('birnima', validated_data)
            simple = SimpleEmployee.objects.filter(employee=instance).exists()
            if simple:
                simple = SimpleEmployee.objects.filter(employee=instance).first()
                print('asd', simple.position)
                simple.position = validated_data.get('position', 'Tikuvchi')
                simple.save()
                simple.hourly_rate = validated_data.get('hourly_rate', simple.hourly_rate)
                simple.working_hours = validated_data.get('working_hours', simple.working_hours)
                simple.save()
                print('birnima')
            else:
                simple = SimpleEmployee.objects.create(
                    employee=instance,
                    position='Tikuvchi',
                    hourly_rate=validated_data.get('hourly_rate'),
                    working_hours=validated_data.get('working_hours'),

                )
                simple.save()
        elif old_type == 'simple' and new_type == 'simple' and instance.payment_type == 'hourly' and validated_data.get(
                'payment_type') == PymentType.HOURLY:
            print('bu yerda', validated_data)
            simple = SimpleEmployee.objects.filter(employee=instance).exists()
            if simple:
                simple = SimpleEmployee.objects.filter(employee=instance).first()
                print('asd', simple.position)
                simple.position = validated_data.get('position', 'Tikuvchi')
                simple.save()
                simple.hourly_rate = validated_data.get('hourly_rate', simple.hourly_rate)
                simple.working_hours = validated_data.get('working_hours', simple.working_hours)
                simple.save()
                print('birnima')
            else:
                simple = SimpleEmployee.objects.create(
                    employee=instance,
                    position='Tikuvchi',
                    hourly_rate=validated_data.get('hourly_rate'),
                    working_hours=validated_data.get('working_hours'),

                )
                simple.save()

        # elif old_type == 'simple' and new_type == 'simple' and validated_data.get('payment_type') == PymentType.HOURLY:
        #     print(1111)
        #     simple = SimpleEmployee.objects.create(
        #         employee=instance,
        #         position='Tikuvchi',
        #         hourly_rate=validated_data.get('hourly_rate'),
        #         working_hours=validated_data.get('working_hours'),
        #
        #     )
        #     simple.save()

    def _handle_status_change(self, instance, new_status, validated_data):
        if new_status == 'reserv':
            # ReserveEmpolyer ni yangilash yoki yaratish
            ReserveEmpolyer.objects.update_or_create(
                employee=instance,  # filter qismi
                defaults={
                    'start_date': validated_data.get('start_date'),
                    'end_date': validated_data.get('end_date'),
                    'starting_salary': validated_data.get('starting_salary'),
                    'status': validated_data.get('reserv_status', ReserveStatus.TRAINING),
                    'comment': validated_data.get('comment')
                }
            )
        elif instance.status == 'reserv' and new_status != 'reserv':
            # Rezerv statusdan chiqqanda status ni o'zgartirish
            reserve_employer = ReserveEmpolyer.objects.filter(employee=instance).first()
            if reserve_employer:
                reserve_employer.status = 'completed'
                reserve_employer.save()


class EmployeerSer(serializers.ModelSerializer):
    group = serializers.CharField(source='group.name', read_only=True, allow_null=True)
    group_id = serializers.IntegerField(source='group.id', read_only=True, allow_null=True)
    department_id = serializers.IntegerField(source="department.id", read_only=True, allow_null=True)
    department_name = serializers.CharField(source='department.name', read_only=True, allow_null=True)

    class Meta:
        model = Employees
        fields = ['id', 'name', 'type', 'img', 'group', 'status', 'group_id', 'department_id', 'department_name']


class EmployeerSer2(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True, allow_null=True)

    class Meta:
        model = Employees
        depth = 1
        fields = ['id', 'name', 'username']
