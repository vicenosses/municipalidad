"""Acceso centralizado a parámetros de cálculo del SGR."""
from decimal import Decimal

from django.core.cache import cache
from django.db import DatabaseError

CLAVE_CACHE = 'sgr:parametros:configuracion'
VALORES_POR_DEFECTO = {
    'tope_cumplimiento': Decimal('120'),
    'suma_ponderaciones_esperada': Decimal('100'),
    'umbral_semaforo_verde': Decimal('1'),
    'umbral_semaforo_amarillo': Decimal('0.60'),
    'incluir_fecha_inicio': True,
    'incluir_fecha_fin': True,
    'descontar_fines_semana': False,
    'dias_no_laborales': (),
}


def limpiar_cache_parametros():
    cache.delete(CLAVE_CACHE)


def obtener_parametros_sgr():
    valores = cache.get(CLAVE_CACHE)
    if valores is not None:
        return valores
    try:
        from sgr.models import ConfiguracionSGR
        fila = ConfiguracionSGR.objects.filter(pk=1).values().first()
    except DatabaseError:
        fila = None
    valores = dict(VALORES_POR_DEFECTO)
    if fila:
        valores.update({clave: fila[clave] for clave in VALORES_POR_DEFECTO})
    cache.set(CLAVE_CACHE, valores, 60)
    return valores
