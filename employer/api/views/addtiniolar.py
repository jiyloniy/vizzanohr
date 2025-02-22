from datetime import datetime

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from authenticate.roles import TransportRole
from authenticate.utils import PHPJWTAuthentication
from employer.api.response import ApiResponse
from employer.api.serializer.transport import MonthSerializer, TransportSerializer, TransportMonthlySerializer
from employer.models.Transport import Transport, Month, TransportMonthly, TransportAttendance


class BaseTransportView(APIView):
    """Barcha transport boshqaruvi uchun asosiy ko'rinish"""

    # Autentifikatsiya va ruxsat tekshirishlarini qo'shing
    permission_classes = [TransportRole]
    authentication_classes = [PHPJWTAuthentication]

class MonthDetailView(BaseTransportView):
    """Oy ma'lumotlarini ko'rish, yangilash va o'chirish"""
    model = Month

    def get(self, request, pk):
        """Bitta oyni ko'rish"""
        try:
            month = get_object_or_404(self.model, pk=pk)
            serializer = MonthSerializer(month)
            return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))


class MonthCloseView(BaseTransportView):
    """Oyni yopish (o'zgartirilmaydigan qilish)"""
    model = Month

    @transaction.atomic
    def post(self, request, pk):
        """Oyni yopish"""
        try:
            month = get_object_or_404(self.model, pk=pk)
            month.is_closed = True
            month.save()
            return ApiResponse.success({"status": "Oy yopildi"}, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))


class MonthReopenView(BaseTransportView):
    """Oyni qayta ochish"""
    model = Month

    @transaction.atomic
    def post(self, request, pk):
        """Oyni qayta ochish"""
        try:
            month = get_object_or_404(self.model, pk=pk)
            month.is_closed = False
            month.save()
            return ApiResponse.success({"status": "Oy ochildi"}, status=status.HTTP_200_OK)
        except Exception as e:
            return ApiResponse.error(str(e))


class MonthStatisticsView(BaseTransportView):
    """Oy uchun statistika ma'lumotlari"""
    model = Month

    def get(self, request, pk):
        """Oy uchun statistikani olish"""
        try:
            month = get_object_or_404(self.model, pk=pk)

            # Transportlar soni
            transport_count = TransportMonthly.objects.filter(month=month).count()
            active_transport_count = TransportMonthly.objects.filter(
                month=month, is_active=True
            ).count()

            # Moliyaviy ma'lumotlar
            total_agreed = TransportMonthly.objects.filter(
                month=month
            ).aggregate(total=Sum('agreed_amount'))['total'] or 0

            total_paid = TransportMonthly.objects.filter(
                month=month
            ).aggregate(total=Sum('total_paid'))['total'] or 0

            total_fuel = TransportMonthly.objects.filter(
                month=month
            ).aggregate(total=Sum('total_fuel'))['total'] or 0

            remaining = total_agreed - total_paid

            # Davomat ma'lumotlari
            attendance_count = TransportAttendance.objects.filter(
                transport_monthly__month=month,
                is_present=True
            ).count()

            return ApiResponse.success({
                'transport_count': transport_count,
                'active_transport_count': active_transport_count,
                'total_agreed_amount': total_agreed,
                'total_paid_amount': total_paid,
                'total_fuel_amount': total_fuel,
                'remaining_amount': remaining,
                'attendance_count': attendance_count,
                'month_status': 'Yopilgan' if month.is_closed else 'Ochiq'
            })
        except Exception as e:
            return ApiResponse.error(str(e))


# ========================= Transportlar boshqaruvi =========================

class TransportListCreateView(BaseTransportView):
    """Transportlar ro'yxatini ko'rish va yangi transport yaratish"""
    model = Transport

    def get(self, request):

        """Barcha transportlar ro'yxatini olish"""
        # Filtrlar
        try:
            name = request.query_params.get('name')
            state_number = request.query_params.get('state_number')
            driver_name = request.query_params.get('driver_name')
            region = request.query_params.get('region')
            branch_id = request.branch_id
            is_active = request.query_params.get('is_active')
            # Branch ID bo'yicha filtrlash
            queryset = Transport.objects.filter(branch_id=branch_id)

            # Qolgan filtrlar
            if name:
                queryset = queryset.filter(name__icontains=name)
            if state_number:
                queryset = queryset.filter(state_number__icontains=state_number)
            if driver_name:
                queryset = queryset.filter(driver_name__icontains=driver_name)
            if region:
                queryset = queryset.filter(region__icontains=region)
            if is_active is not None:
                is_active_bool = is_active.lower() == 'true'
                queryset = queryset.filter(is_active=is_active_bool)

            serializer = TransportSerializer(queryset, many=True)
            return ApiResponse.success(serializer.data)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def post(self, request):
        """Yangi transport yaratish"""
        try:
            data = request.data.copy()
            data['branch_id'] = request.branch_id
            serializer = TransportSerializer(data=data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, status=status.HTTP_201_CREATED)
            return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))


class TransportDetailView(BaseTransportView):
    """Transport ma'lumotlarini ko'rish va yangilash"""
    model = Transport

    def get(self, request, pk):
        """Bitta transportni ko'rish"""
        transport = get_object_or_404(self.model, pk=pk)
        serializer = TransportSerializer(transport)
        return Response(serializer.data)

    @transaction.atomic
    def patch(self, request, pk):
        """Transportni qisman yangilash"""

        try:
            transport = get_object_or_404(self.model, pk=pk)
            serializer = TransportSerializer(transport, data=request.data, partial=True)
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def delete(self, request, pk):
        """
        Transportni o'chirish (aslida o'chirilmasin, faqat faol emas, deb belgilanadi)
        """
        try:
            transport = get_object_or_404(self.model, pk=pk)

            # Transport bog'langan oylik ma'lumotlar mavjudligini tekshirish
            if TransportMonthly.objects.filter(transport=transport).exists():
                # O'chirish o'rniga faol emaslikka o'zgartirish
                transport.is_active = False
                transport.save()
                return Response(
                    {"status": "Transport faol emas deb belgilandi, chunki oylik ma'lumotlar bog'langan"},
                    status=status.HTTP_200_OK
                )

            # Hech qanday bog'lanish yo'q bo'lsa ham faol emaslikka o'zgartirish
            transport.is_active = False
            transport.save()
            return Response(
                {"status": "Transport faol emas deb belgilandi"},
                status=status.HTTP_200_OK
            )
        except Exception as e:
            return ApiResponse.error(str(e))
