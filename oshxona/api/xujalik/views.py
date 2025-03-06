from datetime import datetime

from django.db import transaction
from django.db.models import Sum, Avg, Max, Min, F
from django.db.models.functions import TruncMonth, TruncYear
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.views import APIView

from authenticate.roles import Xujalik
from authenticate.utils import PHPJWTAuthentication
from oshxona.api.xujalik.models import DailyUtilityConsumption, UtilityType
from oshxona.api.xujalik.response import ApiResponse
from oshxona.api.xujalik.serializer import DailyUtilityConsumptionSerializer


class Inspector(APIView):
    permission_classes = [Xujalik]
    authentication_classes = [PHPJWTAuthentication]


class DailyUtilityConsumptionView(Inspector):
    """
    CRUD operations for Daily Utility Consumption
    """

    """
    Advanced Utility Consumption View with comprehensive filtering and aggregation
    """

    def get(self, request):
        """
        Retrieve utility consumption records with advanced filtering and aggregation

        Query Parameters:
        - pk: Specific record ID
        - utility_type: Filter by utility type (electricity/water/gas)
        - start_date: Start date for filtering (YYYY-MM-DD)
        - end_date: End date for filtering (YYYY-MM-DD)
        - aggregate: Type of aggregation (daily/monthly/yearly)
        - summary: Whether to return summary statistics true/false
        """
        try:
            # Base queryset filtered by branch
            queryset = DailyUtilityConsumption.objects.filter(branch_id=request.branch_id)

            # Specific record by ID
            pk = request.query_params.get('pk')
            if pk:
                consumption = get_object_or_404(DailyUtilityConsumption, pk=pk, branch_id=request.branch_id)
                serializer = DailyUtilityConsumptionSerializer(consumption)
                return ApiResponse.success(
                    serializer.data
                )

            # Filtering by utility type
            utility_type = request.query_params.get('utility_type')
            if utility_type and utility_type in dict(UtilityType.CHOICES):
                queryset = queryset.filter(utility_type=utility_type)

            # Date range filtering
            start_date = request.query_params.get('start_date')
            end_date = request.query_params.get('end_date')

            if start_date and end_date:
                try:
                    start = datetime.strptime(start_date, '%Y-%m-%d').date()
                    end = datetime.strptime(end_date, '%Y-%m-%d').date()
                    queryset = queryset.filter(date__range=[start, end])
                except ValueError:
                    return ApiResponse.error({
                        "success": False,
                        "message": "Invalid date format. Use YYYY-MM-DD"
                    }, status=status.HTTP_400_BAD_REQUEST)

            # Aggregation type
            aggregate = request.query_params.get('aggregate')
            summary = request.query_params.get('summary', 'false').lower() == 'true'

            # Perform aggregation based on type
            if aggregate == 'daily':
                queryset = queryset.annotate(
                    total_consumption=F('consumption')
                )
                serializer = DailyUtilityConsumptionSerializer(queryset, many=True)
                data = serializer.data
            elif aggregate == 'monthly':
                queryset = queryset.annotate(
                    month=TruncMonth('date')
                ).values('month', 'utility_type').annotate(
                    total_consumption=Sum('consumption'),
                    avg_consumption=Avg('consumption')
                ).order_by('month')
                data = list(queryset)
            elif aggregate == 'yearly':
                queryset = queryset.annotate(
                    year=TruncYear('date')
                ).values('year', 'utility_type').annotate(
                    total_consumption=Sum('consumption'),
                    avg_consumption=Avg('consumption')
                ).order_by('year')
                data = list(queryset)
            else:
                # Default: return all records
                serializer = DailyUtilityConsumptionSerializer(queryset, many=True)
                data = serializer.data

            # Compute summary statistics if requested
            response_data = {
                "records": data
            }

            if summary:
                # Overall summary statistics
                summary_stats = {
                    "total_consumption": queryset.aggregate(
                        total=Sum('consumption')
                    )['total'] or 0,
                    "average_consumption": queryset.aggregate(
                        avg=Avg('consumption')
                    )['avg'] or 0,
                    "max_consumption": queryset.aggregate(
                        max_val=Max('consumption')
                    )['max_val'] or 0,
                    "min_consumption": queryset.aggregate(
                        min_val=Min('consumption')
                    )['min_val'] or 0
                }
                response_data["summary"] = summary_stats

            return ApiResponse.success(
                response_data
            )

        except Exception as e:
            return ApiResponse.error(str(e), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @transaction.atomic
    def post(self, request):
        """
        Create a new daily utility consumption record
        """
        try:
            # Add current user to the request data
            request.data['created_by'] = request.user.id
            request.data['branch'] = request.branch_id
            serializer = DailyUtilityConsumptionSerializer(data=request.data)
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data, status=status.HTTP_201_CREATED)
            else:
                return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    @transaction.atomic
    def patch(self, request, pk):
        """
        Partially update a daily utility consumption record
        """
        if not pk:
            return ApiResponse.error("Utility consumption record ID is required", status=status.HTTP_400_BAD_REQUEST)

        try:
            consumption = get_object_or_404(DailyUtilityConsumption, pk=pk)
            serializer = DailyUtilityConsumptionSerializer(
                consumption,
                data=request.data,
                partial=True
            )
            if serializer.is_valid():
                serializer.save()
                return ApiResponse.success(serializer.data)
            else:
                return ApiResponse.error(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return ApiResponse.error(str(e))

    def delete(self, request, pk):
        """
        Soft delete a daily utility consumption record
        """
        try:
            # If you want hard delete, replace this with actual deletion
            consumption = get_object_or_404(DailyUtilityConsumption, pk=pk)
            consumption.delete()  # or set is_active to False if you have such a field
            return ApiResponse.success({"message": "Utility consumption record deleted"})
        except Exception as e:
            return ApiResponse.error(str(e))
