from django.urls import path

from ceo.api.views.accseptedmodels import YearsView, CalendarView, ModelsCeo

urlpatterns = [
    path('years/', YearsView.as_view(), name='years'),
    path('calendars/', CalendarView.as_view(), name='calendars'),
    path('calendars/<int:pk>/', CalendarView.as_view(), name='calendars'),
    path('orders/', ModelsCeo.as_view(), name='orders'),
    path('orders/<int:pk>/', ModelsCeo.as_view(), name='orders'),
]
