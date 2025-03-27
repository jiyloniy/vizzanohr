from django.urls import path

from employer.api.views.analitika import OrderListView
from employer.api.views.attandance import DepartmentVew2, AttendanceBulkCreateView, AttendancePatch
from employer.api.views.branchstatistik import AttendanceStatisticsView, GroupStatisticsView
from employer.api.views.debt import MarketView, DebtView, WareHouseDebtView
from employer.api.views.debt_analytics import KitchenDebtAnalyticsView, KitchenMarketAnalyticsView
from employer.api.views.employeeslist import EmployerList
from employer.api.views.employer_worked import EmployerWorkedWorksView
from employer.api.views.incomemoney import IncomeCRUDView, AvailableFundsView, TransportExpenseView, UtilityPaymentView, \
    ExpenseListView, FoodExpenseView, OfficeExpenseView, HygieneExpenseView, ITExpenseView, KitchenDebtExpenseView, \
    WarehouseDebtExpenseView, ModelMaterialsExpenseView, UnexpectedExpenseView, OtherExpenseView, ListleIncomeGetView
from employer.api.views.konstruktor import KostruktorView, KostruktorTrendView
from employer.api.views.kroy import CroyMasterView, CroyMasterTrendView
from employer.api.views.models import OrderModelView, UnassignedEmployeesView, EmployeeOrderModelDetailView
from employer.api.views.order_statistik import OrderAnalyticsView
from employer.api.views.otk import OtkView, OtkTrendView
from employer.api.views.package import PackageOutcomeView, PackageTrendView
from employer.api.views.pdf import PdfForEmployees
from employer.api.views.production_progress import ProductionProgressView
from employer.api.views.progrees import WeeklyProductionAnalyticsView, MonthlyProductionAnalyticsView, \
    YearlyProductionAnalyticsView, ProductionEfficiencyAnalysisView
from employer.api.views.qrcode import AttendancePatchQrcode
from employer.api.views.rentabilllik import ProfitabilityAnalysisView, RentabillikBashoratiView
from employer.api.views.texnolog import TexnologView
from employer.api.views.views import EmployeeListCreateView, EmployeeDetailView, \
    EmployeeFilterView, DepartmentView, GroupView, DepartmentView2
from employer.api.views.warehouse_debt_analytics import WareHouseDebtAnalyticsView, WareHouseMarketAnalyticsView

urlpatterns = [
    path(
        'statistics/',
        AttendanceStatisticsView.as_view(),
        name='branch-statistics'
    ),
    path(
        'statisticsgroup/',
        GroupStatisticsView.as_view(),
        name='branch-statistics'
    ),

    path('pdf/', PdfForEmployees.as_view(), name='pdf'),
    path('order-models/<int:order_model_id>/employees/<int:employee_id>/', EmployeeOrderModelDetailView.as_view()),
    path('models/', OrderModelView.as_view(), name='models'),
    path('models/<int:pk>/', OrderModelView.as_view(), name='models-deteils'),
    path('models/<int:order_model_id>/unassigned/', UnassignedEmployeesView.as_view(), name='unassigned'),
    path('employer/', EmployeeListCreateView.as_view(), name='employer'),
    path('employerlist/', EmployerList.as_view(), name='list'),
    path('department/', DepartmentView.as_view(), name='department'),
    path('departments/', DepartmentView2.as_view(), name='department'),
    path('department/<int:pk>/attendance/', DepartmentVew2.as_view(), name='employer'),
    path('department/<int:pk>/', GroupView.as_view(), name='employer'),
    path('employer/<int:pk>/', EmployeeDetailView.as_view(), name='employer_detail'),
    path('employees/filter/', EmployeeFilterView.as_view(), name='employee-filter'),
    path('attendance/', AttendanceBulkCreateView.as_view(), name='attendance'),
    path('qrcode/', AttendancePatchQrcode.as_view(), name='attendance'),
    path('attendance/<int:pk>/', AttendancePatch.as_view(), name='attendance'),
    path('modelanaltika/', OrderListView.as_view(), name='OrderListView'),
    path('modelanaltika/<int:order_id>/', OrderAnalyticsView.as_view(), name='OrderListView'),
    # qadoqlash
    path('packages/', PackageOutcomeView.as_view(), name='package-outcome'),
    path('packages/<int:pk>/', PackageOutcomeView.as_view(), name='package-outcome'),
    path('packages/trends/', PackageTrendView.as_view(), name='package-outcome-trends'),
    path('texnolog/', TexnologView.as_view(), name='texnolog'),
    path('texnolog/<int:pk>/', TexnologView.as_view(), name='texnolog-detail'),
    path('worked/<int:pk>/', EmployerWorkedWorksView.as_view(), name='worked'),
    path('croy/', CroyMasterView.as_view(), name='kroy'),
    path('croy/<int:pk>/', CroyMasterView.as_view(), name='kroy'),
    path('croy/trend/', CroyMasterTrendView.as_view(), name='kroy'),
    path('otk/', OtkView.as_view(), name='otk'),
    path('otk/<int:pk>/', OtkView.as_view(), name='otk'),
    path('otk/trend/', OtkTrendView.as_view(), name='otk'),
    # Debt related URLs
    path('markets/', MarketView.as_view(), name='market-list'),
    path('markets/<int:pk>/', MarketView.as_view(), name='market-detail'),
    path('debts/', DebtView.as_view(), name='debt-list'),
    path('debts/<int:pk>/', DebtView.as_view(), name='debt-detail'),
    path('warehouse-debts/', WareHouseDebtView.as_view(), name='warehouse-debt-list'),
    path('warehouse-debts/<int:pk>/', WareHouseDebtView.as_view(), name='warehouse-debt-detail'),
    path('konstruktor/', KostruktorView.as_view(), name='konstruktor'),
    path('konstruktor/trend/', KostruktorTrendView.as_view(), name='konstruktor'),
    # Warehouse Debt Analytics URLs
    path('warehouse-debts/analytic/', WareHouseDebtAnalyticsView.as_view(), name='warehouse-debt-analytics'),
    path('warehouse-debts/market-analytics/', WareHouseMarketAnalyticsView.as_view(),
         name='warehouse-market-analytics'),
    path('kitchen/analytic/', KitchenDebtAnalyticsView.as_view(), name='warehouse-debt-analytics'),
    path('kitchen/market-analytics/', KitchenMarketAnalyticsView.as_view(), name='warehouse-market-analytics'),
    path('finances/incomes/', IncomeCRUDView.as_view(), name='warehouse-market-analytics'),
    path('finances/incomes2/', ListleIncomeGetView.as_view(), name='warehouse-market-analytics'),
    path('finances/incomes/<int:pk>/', IncomeCRUDView.as_view(), name='warehouse-market-analytics'),
    path('balance/', AvailableFundsView.as_view(), name='warehouse-market-analytics'),
    path('trnasport/payment/', TransportExpenseView.as_view(), name='tranport-payment'),
    path('trnasport/payment/<int:pk>/', TransportExpenseView.as_view(), name='tranport-payment'),
    path('utilitypaymnt/', UtilityPaymentView.as_view(), name='tranport-payment'),
    path('foodpymnt/<int:pk>/', FoodExpenseView.as_view(), name='food-payment'),
    path('foodpymnt/', FoodExpenseView.as_view(), name='food-payment'),
    path('officepymnt/', OfficeExpenseView.as_view(), name='officepymnt'),
    path('officepymnt/<int:pk>/', OfficeExpenseView.as_view(), name='officepymnt'),
    path('hygienepymnt/', HygieneExpenseView.as_view(), name='hygienepymnt'),
    path('hygienepymnt/<int:pk>/', HygieneExpenseView.as_view(), name='hygienepymnt'),
    path('utilitypaymnt/<int:pk>/', UtilityPaymentView.as_view(), name='hygienepymnt'),
    path('itpymnt/', ITExpenseView.as_view(), name='it-expenses'),
    path('itpymnt/<int:pk>/', ITExpenseView.as_view(), name='it-expense-detail'),
    path('kitchenpymnt/', KitchenDebtExpenseView.as_view(), name='kitchen-debt-expenses'),
    path('kitchenpymnt/<int:pk>/', KitchenDebtExpenseView.as_view(), name='kitchen-debt-expense-detail'),
    path('warehouse-debtpymnt/', WarehouseDebtExpenseView.as_view(), name='warehouse-debt-expenses'),
    path('warehouse-debtpymnt/<int:pk>/', WarehouseDebtExpenseView.as_view(), name='warehouse-debt-expense-detail'),
    path('expenses/', ExpenseListView.as_view(), name='expense-list'),
    path('expenses/<int:pk>/', ExpenseListView.as_view(), name='expense-list'),

    path('model-materialspymnt/', ModelMaterialsExpenseView.as_view(), name='model-materials-expenses'),
    path('model-materialspymnt/<int:pk>/', ModelMaterialsExpenseView.as_view(),
         name='model-materials-expense-detail'),
    path('otherpymnt/', OtherExpenseView.as_view(), name='other-expenses'),
    path('otherpymnt/<int:pk>/', OtherExpenseView.as_view(), name='other-expense-detail'),
    path('unexpectedpymnt/', UnexpectedExpenseView.as_view(), name='unexpected-expenses'),
    path('orderprogres/', ProductionProgressView.as_view(), name='unexpected-expense-detail'),
    path('weekly/work/', WeeklyProductionAnalyticsView.as_view(), name='unexpected-expense-detail'),
    path('weekly/monthly/', MonthlyProductionAnalyticsView.as_view(), name='monthly'),
    path('weekly/yearly/', YearlyProductionAnalyticsView.as_view(), name='monthly'),
    path('weekly/statistik/', ProductionEfficiencyAnalysisView.as_view(), name='monthly'),
    path('profitability/', ProfitabilityAnalysisView.as_view(), name='rentabillik'),
    path('rentabillik-bashorati/', RentabillikBashoratiView.as_view(), name='rentabillik'),

]
