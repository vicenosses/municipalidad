"""Consultas y semáforo del inicio. Solo lectura; no registra auditoría.

El calendario incluye ambos extremos y el día de corte completo: un período
de diez días espera 50% al quinto día. No descuenta días no computables.
"""
from dataclasses import dataclass
from decimal import Decimal
from django.db.models import F, Q
from django.utils import timezone

from sgr.models import Meta, Periodo
from sgr.permisos import ROLES_METAS
from sgr.ponderaciones import ResultadoMeta
from sgr.parametros import obtener_parametros_sgr
from sgr.servicio_indicadores import calc_esperado, calc_semaforo
from usuarios.mixins import obtener_rol
from usuarios.sesion import get_delegacion_activa


@dataclass(frozen=True)
class Semaforo:
    estado: str
    texto: str


def calcular_avance_esperado(periodo, hoy):
    """Porcentaje calendario [0, 100]; None si las fechas son inválidas."""
    return calc_esperado(periodo, hoy)


def calcular_semaforo(real, esperado):
    if esperado == 0:
        return Semaforo('verde', 'Verde: el período aún no tiene avance esperado')
    estado = calc_semaforo(real, esperado)
    if estado == 'sin_datos':
        return Semaforo('sin_datos', 'Avance esperado no calculable')
    if estado == 'verde':
        return Semaforo('verde', 'Verde: al día o sobre lo esperado')
    if estado == 'amarillo':
        return Semaforo('amarillo', 'Amarillo: avance entre los umbrales configurados')
    return Semaforo('rojo', 'Rojo: avance inferior al umbral amarillo')


def obtener_periodo_vigente(hoy):
    """No elige históricos, futuros ni uno arbitrario ante conflictos."""
    candidatos = list(Periodo.objects.filter(activo=True).filter(
        Q(fecha_inicio__lte=hoy, fecha_fin__gte=hoy)
        | Q(fecha_inicio__gt=F('fecha_fin'))
    )[:2])
    if not candidatos:
        return None, 'No hay un período activo vigente para la fecha de corte.'
    if len(candidatos) != 1 or candidatos[0].fecha_inicio > candidatos[0].fecha_fin:
        return None, 'Los períodos activos presentan fechas inválidas o superpuestas. Revise su configuración.'
    return candidatos[0], ''


@dataclass(frozen=True)
class FilaMeta:
    meta: Meta
    resultado: ResultadoMeta
    semaforo: Semaforo


@dataclass(frozen=True)
class FilaFuncionario:
    funcionario: object
    resultado_funcionario: object
    avance_global: object
    semaforo: Semaforo


@dataclass(frozen=True)
class ResultadoEquipo:
    resultado_promedio: object
    avance_global_promedio: object
    cantidad_funcionarios: int


def agrupar_resultados_funcionarios(asignaciones, esperado, parametros=None):
    """Agrega los resultados individuales ya filtrados por período y permisos."""
    from collections import defaultdict

    from decimal import Decimal

    acumulados = defaultdict(lambda: {'funcionario': None, 'resultado': Decimal('0')})
    for resultado in asignaciones:
        fila = acumulados[resultado.asignacion.funcionario_id]
        fila['funcionario'] = resultado.asignacion.funcionario
        fila['resultado'] += resultado.resultado_ponderado
    parametros = parametros or obtener_parametros_sgr()
    total_esperado = parametros['suma_ponderaciones_esperada']
    filas = []
    for datos in acumulados.values():
        avance = datos['resultado'] / total_esperado * Decimal('100') if total_esperado > 0 else None
        filas.append(FilaFuncionario(
            funcionario=datos['funcionario'], resultado_funcionario=datos['resultado'],
            avance_global=avance, semaforo=calcular_semaforo(avance, esperado),
        ))
    return sorted(filas, key=lambda fila: (fila.funcionario.get_full_name().casefold(), fila.funcionario.pk))


def calcular_resultado_equipo(filas_funcionario, parametros=None):
    if not filas_funcionario:
        return None
    from decimal import Decimal

    total = sum((fila.resultado_funcionario for fila in filas_funcionario), Decimal('0'))
    cantidad = len(filas_funcionario)
    resultado = total / Decimal(cantidad)
    avance = sum((fila.avance_global for fila in filas_funcionario if fila.avance_global is not None),
                 Decimal('0')) / Decimal(cantidad)
    return ResultadoEquipo(resultado, avance, cantidad)


def construir_dashboard(
    request, hoy=None, periodo=None, delegacion=None, funcionario=None, meta=None,
):
    hoy = hoy if hoy is not None else timezone.localdate()
    rol = obtener_rol(request.user)
    contexto = {
        'fecha_corte': hoy,
        'contexto_territorial': 'Global: todas las delegaciones',
        'puede_ver_detalle': rol in ROLES_METAS,
        'periodo': None, 'mensaje': '', 'esperado': None, 'filas': [],
        'total_metas': 0, 'metas_calculables': 0, 'metas_incompletas': 0,
        'conteos': dict(verde=0, amarillo=0, rojo=0, sin_datos=0),
        'asignaciones': [], 'actividades': [], 'compromisos': [], 'evidencias': [],
        'cartas': [], 'gestiones_sociales': [], 'hitos': [],
        'funcionario': funcionario, 'meta_seleccionada': meta,
        'resultados_funcionarios': [], 'resultado_equipo': None,
        'parametros_sgr': obtener_parametros_sgr(),
    }
    if rol not in (*ROLES_METAS, 'funcionario', 'verificador'):
        contexto['mensaje'] = 'No tiene un rol habilitado para consultar el Dashboard SGR.'
        return contexto
    if rol != 'administrador' and get_delegacion_activa(request) is None:
        contexto['mensaje'] = 'No tiene una delegación autorizada activa. No se muestran datos territoriales.'
        return contexto
    from sgr.informes import construir_informe

    informe = construir_informe(
        request, periodo=periodo, hoy=hoy, delegacion=delegacion,
        funcionario=funcionario, meta=meta,
    )
    contexto.update(informe)
    contexto['parametros_sgr'] = obtener_parametros_sgr()
    contexto['parametros_sgr']['semaforo_verde_porcentaje'] = (
        contexto['parametros_sgr']['umbral_semaforo_verde'] * Decimal('100')
    )
    contexto['parametros_sgr']['semaforo_amarillo_porcentaje'] = (
        contexto['parametros_sgr']['umbral_semaforo_amarillo'] * Decimal('100')
    )
    contexto['resultados_funcionarios'] = agrupar_resultados_funcionarios(
        contexto.get('asignaciones', []), contexto.get('esperado'), contexto['parametros_sgr'],
    )
    contexto['resultado_equipo'] = calcular_resultado_equipo(
        contexto['resultados_funcionarios'], contexto['parametros_sgr'],
    )
    for fila in contexto['filas']:
        contexto['conteos'][fila.semaforo.estado] += 1
    return contexto
