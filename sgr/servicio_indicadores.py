"""Funciones puras compartidas por el dashboard, los informes y la API."""
from datetime import timedelta
from decimal import Decimal

from sgr.parametros import obtener_parametros_sgr

CERO = Decimal('0')
CIEN = Decimal('100')


def calc_cumplimiento(avance_real, cantidad_objetivo):
    objetivo = Decimal(cantidad_objetivo)
    if objetivo <= CERO:
        raise ValueError('La cantidad objetivo debe ser mayor que cero.')
    return Decimal(avance_real) / objetivo * CIEN


def aplicar_tope(cumplimiento, tope=None):
    tope = Decimal(tope) if tope is not None else obtener_parametros_sgr()['tope_cumplimiento']
    valor = Decimal(cumplimiento)
    return min(valor, tope), valor > tope


def calc_ponderado(cumplimiento_aplicable, ponderacion):
    return Decimal(cumplimiento_aplicable) * Decimal(ponderacion) / CIEN


def calc_esperado(periodo, hoy, parametros=None):
    parametros = parametros or obtener_parametros_sgr()
    inicio, fin = periodo.fecha_inicio, periodo.fecha_fin
    if inicio is None or fin is None or fin < inicio:
        return None
    if not parametros['incluir_fecha_inicio']:
        inicio += timedelta(days=1)
    if not parametros['incluir_fecha_fin']:
        fin -= timedelta(days=1)
    if fin < inicio:
        return CERO
    feriados = set(parametros['dias_no_laborales'] or ())

    def computable(dia):
        if parametros['descontar_fines_semana'] and dia.weekday() >= 5:
            return False
        return dia.isoformat() not in feriados

    total = sum(1 for offset in range((fin - inicio).days + 1)
                if computable(inicio + timedelta(days=offset)))
    if total == 0:
        return CERO
    if hoy < inicio:
        return CERO
    transcurridos = sum(1 for offset in range(min((hoy - inicio).days + 1, (fin - inicio).days + 1))
                        if computable(inicio + timedelta(days=offset)))
    return min(Decimal(transcurridos) / Decimal(total) * CIEN, CIEN)


def calc_semaforo(real, esperado, parametros=None):
    parametros = parametros or obtener_parametros_sgr()
    if esperado is None or not Decimal(esperado).is_finite() or Decimal(esperado) < CERO:
        return 'sin_datos'
    esperado = Decimal(esperado)
    if esperado == CERO:
        return 'verde'
    if real is None or not Decimal(real).is_finite() or Decimal(real) < CERO:
        return 'sin_datos'
    ratio = Decimal(real) / esperado
    if ratio >= parametros['umbral_semaforo_verde']:
        return 'verde'
    if ratio >= parametros['umbral_semaforo_amarillo']:
        return 'amarillo'
    return 'rojo'
