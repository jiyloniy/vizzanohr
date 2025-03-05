from django.urls import path

from oshxona.api.xujalik.analitika import UtilityConsumptionTrendView
from oshxona.api.xujalik.views import DailyUtilityConsumptionView

urlpatterns = [
    path('utility-consumption/', DailyUtilityConsumptionView.as_view()),
    path('utility-consumption/<int:pk>/', DailyUtilityConsumptionView.as_view()),
    path('utility-trend-forecast/', UtilityConsumptionTrendView.as_view()),

]
