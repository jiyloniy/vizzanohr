from rest_framework import serializers


class EmployerValidator:
    @staticmethod
    def validate(data, user):
        """
        Asosiy validatsiya metodi
        """
        try:
            validated_data = EmployerValidator._validate_base_fields(data)

            return validated_data

        except Exception as e:
            raise serializers.ValidationError({"error": str(e)})

    @staticmethod
    def _validate_base_fields(data):
        required_fields = {
            'name': 'FIO',
            'phone': 'Telefon',
            'passport_number': 'Passport',
            'department': "Bo'lim"

        }

        validated_data = {}
        for field, label in required_fields.items():
            if not data.get(field):
                raise serializers.ValidationError(f"{label} ko'rsatilmagan")



        return validated_data
