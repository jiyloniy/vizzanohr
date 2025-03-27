# urls.py
from django.urls import path

from employer.api.views.loan import EmployeeLoanView, LoanRepaymentView, EmployeeLoansListView, \
    EmployeeLoansOverviewView, EmployeeLoanDetailView, EmployeeLoanUpdateView, EmployeeLoanCancelView, \
    EmployeeLoanForgiveView, EmployeeLoanReminderView, EmployeeLoanEligibilityView

urlpatterns = [
    # Create and repay loans
    path('employee-loans/create/', EmployeeLoanView.as_view(), name='employee_loan_create'),
    path('employee-loans/repay/', LoanRepaymentView.as_view(), name='employee_loan_repay'),

    # List and statistics
    path('employee-loans/', EmployeeLoansListView.as_view(), name='employee_loans_list'),
    path('employee-loans/overview/', EmployeeLoansOverviewView.as_view(), name='employee_loans_overview'),

    # View, update and delete specific loan
    path('employee-loans/<int:loan_id>/', EmployeeLoanDetailView.as_view(), name='employee_loan_detail'),
    path('employee-loans/<int:loan_id>/update/', EmployeeLoanUpdateView.as_view(), name='employee_loan_update'),

    # Cancel and forgive loans
    path('employee-loans/<int:loan_id>/cancel/', EmployeeLoanCancelView.as_view(), name='employee_loan_cancel'),
    path('employee-loans/<int:loan_id>/forgive/', EmployeeLoanForgiveView.as_view(), name='employee_loan_forgive'),

    # Overdue loans
    path('employee-loans/overdue/', EmployeeLoanReminderView.as_view(), name='employee_loan_overdue'),

    # Employee loan eligibility
    path('employee/<int:employee_id>/loan-eligibility/', EmployeeLoanEligibilityView.as_view(),
         name='employee_loan_eligibility'),
]