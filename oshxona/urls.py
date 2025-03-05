from django.urls import path

from oshxona.api.views.cooked import CookedMealView, ConFirimCooked, OutcomePDFView
from oshxona.api.views.views import (
    IncomeView, ProductView, StockView, BranchTransferView,
    RecipeView, PriceTrackingView,
    KitchenAnalyticsView, MealPredictionView, PdfView, OutcomeView, BrnachesVew, AttandanceForCooker,
    EmployerSupplierView
)

urlpatterns = [
    # Income (Kirim) endpoints
    path('outcomes/<int:pk>/pdf/', OutcomePDFView.as_view(), name='single-outcome-pdf-export'),
    path('outcomes/<int:pk>/', OutcomeView.as_view(), name='outcome-detail'),
    path('outcomes/', OutcomeView.as_view(), name='outcome-list'),
    path('incomes/', IncomeView.as_view(), name='income-list'),
    path('incomes/<int:pk>/', IncomeView.as_view(), name='income-detail'),
    path('incomes/<int:pk>/pdf/', PdfView.as_view()),

    # Product endpoints
    path('products/', ProductView.as_view(), name='product-list'),
    path('products/<int:pk>/', ProductView.as_view(), name='product-detail'),

    # Stock endpoints
    path('stocks/', StockView.as_view(), name='stock-list'),

    # Branch Transfer endpoints
    path('transfers/', BranchTransferView.as_view(), name='transfer-list'),
    path('transfers/<int:pk>/', BranchTransferView.as_view(), name='transfer-detail'),

    # Recipe endpoints
    path('recipes/', RecipeView.as_view(), name='recipe-list'),
    path('recipes/<int:pk>/', RecipeView.as_view(), name='recipe-detail'),

    # Cooked Meal endpoints
    path('cooked-meals/', CookedMealView.as_view(), name='cooked-meal-list'),
    path('cooked-meals/<int:pk>/', CookedMealView.as_view(), name='cooked-meal-detail'),
    path('cooked-meals/<int:pk>/confirm/', ConFirimCooked.as_view(), name='cooked-meal-detail'),

    # Price Tracking endpoints
    path('prices/', PriceTrackingView.as_view(), name='price-list'),
    path('prices/<int:pk>/', PriceTrackingView.as_view(), name='price-detail'),

    # Analytics endpoints
    path('attendance/', AttandanceForCooker.as_view(), name='Attandance'),
    path('brnaches/', BrnachesVew.as_view(), name='BrnachesVew'),
    path('analytics/', KitchenAnalyticsView.as_view(), name='kitchen-analytics'),
    path('analytics/predictions/', MealPredictionView.as_view(), name='meal-predictions'),
    path('employers/', EmployerSupplierView.as_view(), name='employers'),
]
