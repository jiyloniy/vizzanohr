from django.urls import path

from employer.api.views.attandance import AttendanceView, DepartamenVew2
from employer.api.views.views import EmployeeListCreateView, EmployeeDetailView, EmployeeBulkUpdateView, \
    EmployeeFilterView, DepartmentView, GroupView

urlpatterns = [
    path('employer/', EmployeeListCreateView.as_view(), name='employer'),
    path('employer/', EmployeeListCreateView.as_view(), name='employer'),
    path('department/', DepartmentView.as_view(), name='employer'),
    path('department/<int:pk>/attendance/', DepartamenVew2.as_view(), name='employer'),
    path('department/<int:pk>/', GroupView.as_view(), name='employer'),
    path('employer/<int:pk>/', EmployeeDetailView.as_view(), name='employer_detail'),
    path('employer/<int:pk>/bulk/', EmployeeBulkUpdateView.as_view(), name='employer_detail'),
    path('employees/filter/', EmployeeFilterView.as_view(), name='employee-filter'),
    path('attendance/', AttendanceView.as_view(), name='attendance-list'),
    path('attendance/<int:attendance_id>/', AttendanceView.as_view(), name='attendance-detail'),
]
