"""Cálculo individual basado en aportes revisados del período correspondiente."""
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from sgr.parametros import obtener_parametros_sgr
from sgr.models import AporteIndicador
from sgr.servicio_indicadores import aplicar_tope, calc_cumplimiento, calc_ponderado


@dataclass(frozen=True)
class ResultadoAsignacion:
    asignacion: object
    cantidad: int
    cumplimiento: Decimal
    cumplimiento_aplicable: Decimal
    resultado_ponderado: Decimal
    tope_aplicado: bool = False


def aportes_asignacion(asignacion):
    if not asignacion.activa:
        return AporteIndicador.objects.none()
    aportes = AporteIndicador.objects.filter(
        indicador__meta=asignacion.meta,
        actividad__responsable=asignacion.funcionario,
        actividad__fecha__range=(asignacion.meta.periodo.fecha_inicio, asignacion.meta.periodo.fecha_fin),
        estado=AporteIndicador.Estado.CUMPLE,
    )
    indicadores = list(asignacion.indicadores.all())
    if indicadores:
        aportes = aportes.filter(indicador_id__in=[indicador.pk for indicador in indicadores])
    return aportes.select_related('actividad', 'indicador').order_by('-actividad__fecha', '-pk')


def calcular_resultado_asignacion(asignacion):
    return calcular_resultado_con_cantidad(asignacion, aportes_asignacion(asignacion).count())


def calcular_resultado_con_cantidad(asignacion, cantidad):
    cumplimiento = calc_cumplimiento(cantidad, asignacion.cantidad_objetivo)
    aplicable, tope_aplicado = aplicar_tope(cumplimiento)
    return ResultadoAsignacion(
        asignacion, cantidad, cumplimiento, aplicable,
        calc_ponderado(aplicable, asignacion.ponderacion), tope_aplicado,
    )


@transaction.atomic
def activar_planificacion(funcionario, periodo):
    """Activa en bloque el plan solo si la suma del período coincide con el parámetro."""
    from django.contrib.auth import get_user_model
    from django.utils import timezone

    from sgr.models import AsignacionMeta

    get_user_model().objects.select_for_update().get(pk=funcionario.pk)
    asignaciones = list(AsignacionMeta.objects.select_for_update().filter(
        funcionario=funcionario, meta__periodo=periodo,
    ).select_related('meta').order_by('pk'))
    if not asignaciones:
        raise ValidationError('El funcionario no tiene asignaciones para este período.')
    esperado = obtener_parametros_sgr()['suma_ponderaciones_esperada']
    total = sum((asignacion.ponderacion for asignacion in asignaciones), Decimal('0'))
    if total != esperado:
        raise ValidationError(
            f'La suma del plan es {total}%; debe ser exactamente {esperado}% antes de activarlo.'
        )
    pendientes = [asignacion for asignacion in asignaciones if not asignacion.activa]
    if pendientes:
        AsignacionMeta.objects.filter(pk__in=[item.pk for item in pendientes]).update(
            activa=True, actualizada_en=timezone.now(),
        )
    return pendientes, esperado
