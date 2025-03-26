from django.urls import path

from ceo.api.views.accseptedmodels import YearsView, CalendarView, ModelsCeo
from ceo.api.views.komunal import GasConsumptionView, ElectricityConsumptionView, WaterConsumptionView, ProfitTaxView

urlpatterns = [
    path('years/', YearsView.as_view(), name='years'),
    path('calendars/', CalendarView.as_view(), name='calendars'),
    path('calendars/<int:pk>/', CalendarView.as_view(), name='calendars'),
    path('orders/', ModelsCeo.as_view(), name='orders'),
    path('orders/<int:pk>/', ModelsCeo.as_view(), name='orders'),
    # Gaz sarfiyoti
    path('gas-consumption/', GasConsumptionView.as_view(), name='gas-consumption-list'),
    path('gas-consumption/<int:pk>/', GasConsumptionView.as_view(), name='gas-consumption-detail'),

    # Elektr sarfiyoti
    path('electricity-consumption/', ElectricityConsumptionView.as_view(), name='electricity-consumption-list'),
    path('electricity-consumption/<int:pk>/', ElectricityConsumptionView.as_view(),
         name='electricity-consumption-detail'),

    # Suv sarfiyoti
    path('water-consumption/', WaterConsumptionView.as_view(), name='water-consumption-list'),
    path('water-consumption/<int:pk>/', WaterConsumptionView.as_view(), name='water-consumption-detail'),

    # Foyda solig'i
    path('profit-tax/', ProfitTaxView.as_view(), name='profit-tax-list'),
    path('profit-tax/<int:pk>/', ProfitTaxView.as_view(), name='profit-tax-detail'),
]
