from django.urls import path

from employer.api.views.salarypayment import EmployeePaymentView, BulkEmployeePaymentView, EmployeeBalanceListView, \
    EmployeeBalanceDetailView, DepartmentBalanceSummaryView, OrderModelBalanceDetailView, \
    OrderModelSummaryView, OrderModelBalanceListView, SummaryBalanceView, OrderModelBalanceListViewF

urlpatterns = [
    path(
        'employerpayment/',
        EmployeePaymentView.as_view(),
        name='branch-statistics'
    ),
    path(
        'employerpayment/bulck/',
        BulkEmployeePaymentView.as_view(),
        name='branch-statistics'
    ),
    path('employees/balances/', EmployeeBalanceListView.as_view(), name='employee-balance-list'),
    path('employees/balances/<int:employee_id>/', EmployeeBalanceDetailView.as_view(), name='employee-balance-detail'),
    path('departments/balances/', DepartmentBalanceSummaryView.as_view(), name='department-balance-summary'),

    # Bulk payment endpoint
    path('employees/bulk-payment/', BulkEmployeePaymentView.as_view(), name='bulk-employee-payment'),
    path('orders/models/balances/<int:model_id>/', OrderModelBalanceDetailView.as_view(),
         name='order-model-balance-detail'),
    path('orders/models/balances/summary/', OrderModelSummaryView.as_view(), name='order-model-balance-summary'),
    path('orders/models/list/', OrderModelBalanceListView.as_view(), name='order-model-balance-list'),
    path('orders/models/list2/', OrderModelBalanceListViewF.as_view(), name='order-model-balance-list'),
    path('salary/dashboard/', SummaryBalanceView.as_view(), name='dashboard'),

]
