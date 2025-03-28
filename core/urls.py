from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include
from drf_yasg import openapi
from drf_yasg.views import get_schema_view

from core.excel import ExportEmployeesExcel
from core.login import LoginView

# Swagger uchun schema view
schema_view = get_schema_view(
    openapi.Info(
        title="Attendance API",
        default_version="v1",
        description="API documentation for Attendance system",
        terms_of_service="https://www.google.com/policies/terms/",
        contact=openapi.Contact(email="contact@example.com"),
        license=openapi.License(name="BSD License"),
    ),
    public=True,
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('employer.urls')),
    path('api/', include('employer.loan_urls')),
    path('api/', include('employer.salary_patterns')),
    path('api/', include('employer.transport_urls')),
    path('api/kitchen/', include('oshxona.urls')),
    path('api/inspector/', include('oshxona.api.xujalik.urls')),
    path('api/ceo/', include('ceo.urls')),
    path('api/login/', LoginView.as_view()),
    path('api/', include('user.ursl')),
    path('api/export-employees/', ExportEmployeesExcel.as_view()),

]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
