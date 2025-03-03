from django.urls import path
from oshxona.api.views.views import (
    IncomeView, ProductView, StockView, BranchTransferView,
    RecipeView, CookedMealView,  PriceTrackingView,
    KitchenAnalyticsView, MealPredictionView
)

urlpatterns = [
    # Income (Kirim) endpoints
    path('incomes/', IncomeView.as_view(), name='income-list'),
    path('incomes/<int:pk>/', IncomeView.as_view(), name='income-detail'),
    
    # Product endpoints
    path('products/', ProductView.as_view(), name='product-list'),
    path('products/<int:pk>/', ProductView.as_view(), name='product-detail'),
    
    # Stock endpoints
    path('stocks/', StockView.as_view(), name='stock-list'),
    path('stocks/<int:pk>/', StockView.as_view(), name='stock-detail'),
    
    # Branch Transfer endpoints
    path('transfers/', BranchTransferView.as_view(), name='transfer-list'),
    path('transfers/<int:pk>/', BranchTransferView.as_view(), name='transfer-detail'),
    
    # Recipe endpoints
    path('recipes/', RecipeView.as_view(), name='recipe-list'),
    path('recipes/<int:pk>/', RecipeView.as_view(), name='recipe-detail'),
    
    # Cooked Meal endpoints
    path('cooked-meals/', CookedMealView.as_view(), name='cooked-meal-list'),
    path('cooked-meals/<int:pk>/', CookedMealView.as_view(), name='cooked-meal-detail'),
    
   
    
    # Price Tracking endpoints
    path('prices/', PriceTrackingView.as_view(), name='price-list'),
    path('prices/<int:pk>/', PriceTrackingView.as_view(), name='price-detail'),
    
    # Analytics endpoints
    path('analytics/', KitchenAnalyticsView.as_view(), name='kitchen-analytics'),
    path('analytics/predictions/', MealPredictionView.as_view(), name='meal-predictions'),
]
