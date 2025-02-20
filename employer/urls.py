from django.urls import path

from employer.api.views.analitika import OrderListView
from employer.api.views.attandance import DepartmentVew2, AttendanceBulkCreateView, AttendancePatch
from employer.api.views.branchstatistik import AttendanceStatisticsView
from employer.api.views.models import OrderModelView, UnassignedEmployeesView, EmployeeOrderModelDetailView
from employer.api.views.order_statistik import OrderAnalyticsView
from employer.api.views.pdf import PdfForEmployees
from employer.api.views.qrcode import AttendancePatchQrcode
from employer.api.views.transport import TransportView, TransportAttendanceView, TransportSalaryView
from employer.api.views.views import EmployeeListCreateView, EmployeeDetailView, \
    EmployeeFilterView, DepartmentView, GroupView

urlpatterns = [
    path(
        'statistics/',
        AttendanceStatisticsView.as_view(),
        name='branch-statistics'
    ),

    path('employer/', EmployeeListCreateView.as_view(), name='employer'),
    path('pdf/', PdfForEmployees.as_view(), name='pdf'),
    path('order-models/<int:order_model_id>/employees/<int:employee_id>/', EmployeeOrderModelDetailView.as_view()),
    path('models/', OrderModelView.as_view(), name='models'),
    path('models/<int:pk>/', OrderModelView.as_view(), name='models-deteils'),
    path('models/<int:order_model_id>/unassigned/', UnassignedEmployeesView.as_view(), name='unassigned'),
    path('employer/', EmployeeListCreateView.as_view(), name='employer'),
    path('department/', DepartmentView.as_view(), name='department'),
    path('department/<int:pk>/attendance/', DepartmentVew2.as_view(), name='employer'),
    path('department/<int:pk>/', GroupView.as_view(), name='employer'),
    path('employer/<int:pk>/', EmployeeDetailView.as_view(), name='employer_detail'),
    path('employees/filter/', EmployeeFilterView.as_view(), name='employee-filter'),
    path('attendance/', AttendanceBulkCreateView.as_view(), name='attendance'),
    path('qrcode/', AttendancePatchQrcode.as_view(), name='attendance'),
    path('attendance/<int:pk>/', AttendancePatch.as_view(), name='attendance'),
    path('modelanaltika/', OrderListView.as_view(), name='OrderListView'),
    path('modelanaltika/<int:order_id>/', OrderAnalyticsView.as_view(), name='OrderListView'),
    path('transport/', TransportView.as_view(), name='transport'),
    path('transport/<int:transport_id>/', TransportView.as_view(), name='transport'),
    path('attandance/transport/', TransportAttendanceView.as_view(), name='attandance'),
    path('transport/salary/', TransportSalaryView.as_view(), name='salary'),


]
