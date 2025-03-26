from django.db import transaction

from ceo.api.serializers.bonus import AttendanceBonusSerializer
from ceo.api.views.accseptedmodels import CeoRule
from ceo.models import AttendanceBonus
from employer.api.response import ApiResponse


class AttendanceBonusView(CeoRule):
    def get(self, request):
        try:
            branch_id = request.branch_id

            # Faol bonuslarni olish
            is_active = request.GET.get('is_active', 'true').lower() == 'true'

            # Bonus turini filter qilish
            calculation_type = request.GET.get('calculation_type', None)
            period_type = request.GET.get('period_type', None)

            queryset = AttendanceBonus.objects.filter(branch_id=branch_id, is_active=is_active)

            if calculation_type:
                queryset = queryset.filter(calculation_type=calculation_type)

            if period_type:
                queryset = queryset.filter(period_type=period_type)

            bonuses = queryset.order_by('-updated_at')

            datas = AttendanceBonusSerializer(bonuses, many=True).data
            return ApiResponse.success(datas, message='Davomat bonuslari ro\'yxati', status=200)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def post(self, request):
        try:
            branch_id = request.branch_id
            data = request.data.copy()
            data['branch'] = branch_id

            serializer = AttendanceBonusSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Bonus muvaffaqiyatli yaratildi', status=201)
            else:
                return ApiResponse.error(message=str(serializer.errors), status=400)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def patch(self, request, pk):
        try:
            branch_id = request.branch_id
            bonus = AttendanceBonus.objects.filter(branch_id=branch_id).get(pk=pk)
            serializer = AttendanceBonusSerializer(bonus, data=request.data, partial=True)

            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, message='Bonus muvaffaqiyatli yangilandi')
            else:
                return ApiResponse.error(message=str(serializer.errors), status=400)
        except AttendanceBonus.DoesNotExist:
            return ApiResponse.error(message="Bonus topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)

    @transaction.atomic
    def delete(self, request, pk):
        try:
            branch_id = request.branch_id
            bonus = AttendanceBonus.objects.filter(branch_id=branch_id).get(pk=pk)

            # Bonusni o'chirib tashlash o'rniga, faol emasligini belgilash
            bonus.is_active = False
            bonus.save()

            return ApiResponse.success(None, message='Bonus faol emas holatiga o\'tkazildi')
        except AttendanceBonus.DoesNotExist:
            return ApiResponse.error(message="Bonus topilmadi", status=404)
        except Exception as e:
            return ApiResponse.error(message=str(e), status=400)
