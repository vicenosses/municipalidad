from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView, SpectacularRedocView

from config.views import HomeView
from config.eliminacion import EliminarRegistroView
from evidencias.views import EvidenciaArchivoView
from usuarios.auth_views import (
    LoginSGRView,
    RecuperacionCodigoView,
    RecuperacionNuevaView,
    RecuperacionSolicitarView,
    RecuperacionEnlaceView,
    ActivacionCuentaView,
)

urlpatterns = [
    path('api/esquema/', SpectacularAPIView.as_view(), name='api-esquema'),
    path('api/documentacion/', SpectacularSwaggerView.as_view(url_name='api-esquema'), name='api-documentacion'),
    path('api/swagger/', SpectacularSwaggerView.as_view(url_name='api-esquema'), name='api-swagger'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='api-esquema'), name='api-redoc'),
    path('api/v1/', include('api.urls')),
    path('eliminar/<str:tipo>/<int:pk>/', EliminarRegistroView.as_view(), name='eliminar_registro'),
    path('admin/', admin.site.urls),
    path('login/', LoginSGRView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('recuperacion/', RecuperacionSolicitarView.as_view(), name='recuperacion_solicitar'),
    path('activar/<uidb64>/<token>/', ActivacionCuentaView.as_view(), name='activar_cuenta'),
    path('recuperacion/enlace/<uidb64>/<token>/', RecuperacionEnlaceView.as_view(), name='recuperacion_enlace'),
    path('recuperacion/codigo/', RecuperacionCodigoView.as_view(), name='recuperacion_codigo'),
    path('recuperacion/nueva/', RecuperacionNuevaView.as_view(), name='recuperacion_nueva'),
    path('', HomeView.as_view(), name='home'),
    path('usuarios/', include('usuarios.urls')),
    path('evidencias/', include('evidencias.urls')),
    path('agenda/', include('agenda.urls')),
    path('auditoria/', include('auditoria.urls')),
    path('sgr/', include('sgr.urls')),
    path(
        f'{settings.MEDIA_URL.lstrip("/").rstrip("/")}/evidencias/<int:pk>/',
        EvidenciaArchivoView.as_view(),
        name='evidencia_archivo',
    ),
    path('catalogos/', include('catalogos.urls')),
    path('atenciones/', include('atenciones.urls')),
]

handler403 = 'django.views.defaults.permission_denied'
handler404 = 'api.errores.no_encontrado'
handler500 = 'api.errores.error_interno'
