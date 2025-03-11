from django.urls import path

from employer.api.views.transport import YearsListView, MonthCreateView, ByYearDeteil, TransporConnectMonth, \
    TransportAttendanceView, TransportAttendanceDetailView, TransportCRUDView, TransportPaymentCreateView, \
    MonthCloseView, TransportAnnualStatisticsView, TransportMonthlyStatisticsView, TransportTrendsView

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
    path('transport/payment/create/', TransportPaymentCreateView.as_view(), name='transport-payment-create'),
    # path('transport/payment/{id}/update/', TransportPaymentCreateView.as_view(), name='transport-payment-create'),
    # path('transport/payment/{id}/delete/', TransportPaymentCreateView.as_view(), name='transport-payment-create'),

    # Oy boshqarish API
    path('month/<int:pk>/toggle-close/', MonthCloseView.as_view(), name='month-toggle-close'),

    # Statistika API
    path('transport/statistics/annual/', TransportAnnualStatisticsView.as_view(), name='transport-annual-statistics'),
    path('transport/statistics/annual/<int:year>/', TransportAnnualStatisticsView.as_view(),
         name='transport-annual-statistics-by-year'),
    path('transport/statistics/monthly/<int:month_id>/', TransportMonthlyStatisticsView.as_view(),
         name='transport-monthly-statistics'),
    path('transport/statistics/trends/', TransportTrendsView.as_view(), name='transport-trends'),

]
