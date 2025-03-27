from django.urls import path

from employer.api.views import salary2, loan

urlpatterns = [
    # Oylik to'lovlari endpointlari
    path('salary-payments/<int:pk>/update/', salary2.SalaryPaymentUpdateView.as_view(), name='update_salary_payment'),
    path('salary-payments/<int:pk>/delete/', salary2.SalaryPaymentDeleteView.as_view(), name='delete_salary_payment'),
    path('employees/<int:employee_id>/salary-periods/', salary2.EmployeeSalaryPeriodsView.as_view(),
         name='employee_salary_periods'),
    path('salary-payments/<int:payment_id>/', salary2.SalaryPaymentDetailView.as_view(), name='salary_payment_details'),
    path('salary-payments/by-date/', salary2.SalaryPaymentsByDateView.as_view(), name='salary_payments_by_date'),
    path('salary-payments/summary-by-date/', salary2.SalaryPaymentSummaryByDateView.as_view(),
         name='salary_payments_summary_by_date'),
    path('salary-payments/summary-by-month/', salary2.SalaryPaymentSummaryByMonthView.as_view(),
         name='salary_payments_summary_by_month'),

    # Avans to'lovlari endpointlari
    path('advance-payments/<int:pk>/update/', salary2.AdvancePaymentUpdateView.as_view(),
         name='update_advance_payment'),
    path('advance-payments/<int:pk>/delete/', salary2.AdvancePaymentDeleteView.as_view(),
         name='delete_advance_payment'),
    path('employees/<int:employee_id>/advance-periods/', salary2.EmployeeAdvancePeriodsView.as_view(),
         name='employee_advance_periods'),
    path('advance-payments/<int:advance_id>/', salary2.AdvancePaymentDetailView.as_view(),
         name='advance_payment_details'),
    path('advance-payments/by-date/', salary2.AdvancePaymentsByDateView.as_view(), name='advance_payments_by_date'),
    path('advance-payments/summary-by-date/', salary2.AdvancePaymentSummaryByDateView.as_view(),
         name='advance_payments_summary_by_date'),
    path('advance-payments/summary-by-month/', salary2.AdvancePaymentSummaryByMonthView.as_view(),
         name='advance_payments_summary_by_month'),

    # Xodim moliyaviy ma'lumotlari endpointlari
    path('employees/<int:employee_id>/financial-details/', salary2.EmployeeFinancialDetailsView.as_view(),
         name='employee_financial_details'),

    # Xodim qarzlari endpointlari
    path('employee-loans/create/', loan.EmployeeLoanView.as_view(), name='create_loan'),
    path('employee-loans/repay/', loan.LoanRepaymentView.as_view(), name='repay_loan'),
    path('employee-loans/', loan.EmployeeLoansListView.as_view(), name='list_loans'),
    path('employee-loans/<int:loan_id>/', loan.EmployeeLoanDetailView.as_view(), name='loan_details'),
    path('employee-loans/<int:loan_id>/cancel/', loan.EmployeeLoanCancelView.as_view(), name='cancel_loan'),
    path('employee-loans/<int:loan_id>/forgive/', loan.EmployeeLoanForgiveView.as_view(), name='forgive_loan'),
    path('employee-loans/overdue/', loan.EmployeeLoanReminderView.as_view(), name='overdue_loans'),
    path('employee-loans/<int:loan_id>/update/', loan.EmployeeLoanUpdateView.as_view(), name='update_loan'),
    path('employee-loans/eligibility/<int:employee_id>/', loan.EmployeeLoanEligibilityView.as_view(),
         name='loan_eligibility'),
    path('employee-loans/overview/', loan.EmployeeLoansOverviewView.as_view(), name='loans_overview'),
]
