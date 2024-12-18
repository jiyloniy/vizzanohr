from django.urls import path

from .attandance import CheckinView, CheckOutView
from .group import GroupView
from .views import EmployerDetail, EmployerView, BlackListView, LengthsView

urlpatterns = [
    path('employer/', EmployerView.as_view(), name='employer'),
    path('employer/<int:pk>', EmployerDetail.as_view(), name='employer_detail'),
    path('checkin/', CheckinView.as_view(), name='checkin'),
    path('checkout/', CheckOutView.as_view(), name='checkout'),
    path('blacklist/', BlackListView.as_view(), name='blackList'),
    # path('pendinglist/',PendingView.as_view(),name='pandingList'),
    path('group/', GroupView.as_view(), name='group'),
    path('lengths/', LengthsView.as_view(), name='lengths'),
]
