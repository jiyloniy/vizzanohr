from django.urls import path

from employer.api.views.transport import YearsListView, MonthCreateView, ByYearDeteil, TransporConnectMonth, \
    TransportAttendanceView, TransportAttendanceDetailView, TransportCRUDView

urlpatterns = [
    path('years/', YearsListView.as_view(), name='employer-years-list'),
    path('month/', MonthCreateView.as_view(), name='month-create'),
    path('yeardeteil/', ByYearDeteil.as_view(), name='year_deteil'),
    path('connect/', TransporConnectMonth.as_view(), name='connect'),
    path('connect/<int:pk>/', TransporConnectMonth.as_view(), name='connect'),
    path('attendancetransport/', TransportAttendanceView.as_view(), name='attendancetransport'),
    path('attendancetransport/<int:pk>/', TransportAttendanceDetailView.as_view(), name='attendancetransportpatch'),
    path('transport/', TransportCRUDView.as_view(), name='transport-list-create'),
    path('transport/<int:pk>/', TransportCRUDView.as_view(), name='transport-detail'),
]
