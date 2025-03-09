from django.urls import path

from ceo.api.views.accseptedmodels import YearsView, CalendarView

urlpatterns = [
    path('years/', YearsView.as_view(), name='years'),
    path('calendars/', CalendarView.as_view(), name='calendars'),
    path('calendars/<int:pk>/', CalendarView.as_view(), name='calendars'),
]
