from datetime import datetime

from django.db.models import Sum, Avg, Min, Max, StdDev
from rest_framework import status
from rest_framework.response import Response

from .models import DailyUtilityConsumption, UtilityType
from .views import Inspector


class UtilityConsumptionTrendView(Inspector):
    """
    Simplified Utility Consumption Trend and Statistics Analysis
    """

    def calculate_trend(self, queryset):
        """
        Basic trend calculation
        """
        if not queryset.exists():
            return None

        # Calculate basic trend indicators
        total = queryset.aggregate(
            total_consumption=Sum('consumption'),
            average_consumption=Avg('consumption'),
            min_consumption=Min('consumption'),
            max_consumption=Max('consumption'),
            std_deviation=StdDev('consumption')
        )

        # Determine trend direction
        first_value = queryset.first().consumption
        last_value = queryset.last().consumption

        trend_type = (
            "Increasing" if last_value > first_value else
            "Decreasing" if last_value < first_value else
            "Stable"
        )

        return {
            "trend_type": trend_type,
            "total_consumption": float(total['total_consumption'] or 0),
            "average_consumption": float(total['average_consumption'] or 0),
            "min_consumption": float(total['min_consumption'] or 0),
            "max_consumption": float(total['max_consumption'] or 0),
            "standard_deviation": float(total['std_deviation'] or 0),
            "trend_description": (
                "Iste'mol barqaror o'sib bormoqda" if trend_type == "Increasing" else
                "Iste'mol asta-sekin kamaymoqda" if trend_type == "Decreasing" else
                "Iste'mol barqaror holda qolmoqda"
            )

        }

    def get(self, request):
        """
        Retrieve utility consumption trends

        Query Parameters:
        - utility_type (optional): Specific utility type
        - start_date (optional): Start date for analysis
        - end_date (optional): End date for analysis
        """
        try:
            # Base queryset for all branches
            queryset = DailyUtilityConsumption.objects.filter(
                branch_id=request.branch_id
            )

            # Optional utility type filtering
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
                    return Response({
                        "success": False,
                        "message": "Invalid date format. Use YYYY-MM-DD"
                    }, status=status.HTTP_400_BAD_REQUEST)

            # Prepare trend analyses
            results = {
                "electricity": self.calculate_trend(
                    queryset.filter(utility_type=UtilityType.ELECTRICITY)
                ),
                "water": self.calculate_trend(
                    queryset.filter(utility_type=UtilityType.WATER)
                ),
                "gas": self.calculate_trend(
                    queryset.filter(utility_type=UtilityType.GAS)
                )
            }

            # If a specific utility type was requested, return only that
            if utility_type:
                results = results.get(utility_type)

            return Response({
                "success": True,
                "data": results
            })

        except Exception as e:
            return Response({
                "success": False,
                "message": str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

# U
