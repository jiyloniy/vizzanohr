from django.urls import path

from .views import RoleView, LidCreateView

urlpatterns = [
    path('role/', RoleView.as_view(), name='role'),
    path('lids/', LidCreateView.as_view(), name='lids'),
    path('lids/<int:pk>/', LidCreateView.as_view(), name='lid-detail'),
]
