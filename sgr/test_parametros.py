from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.test import TestCase

from sgr.models import ConfiguracionSGR
from sgr.parametros import limpiar_cache_parametros, obtener_parametros_sgr
from sgr.servicio_indicadores import aplicar_tope, calc_esperado, calc_semaforo


class ParametrosIndicadoresTests(TestCase):
    def setUp(self):
        limpiar_cache_parametros()
        self.config = ConfiguracionSGR.objects.get(pk=1)

    def tearDown(self):
        limpiar_cache_parametros()

    def test_tope_es_configurable_y_reporta_si_se_aplico(self):
        self.config.tope_cumplimiento = Decimal('125')
        self.config.save()
        self.assertEqual(aplicar_tope(Decimal('130')), (Decimal('125'), True))
        self.assertEqual(aplicar_tope(Decimal('120')), (Decimal('120'), False))

    def test_esperado_respeta_fechas_habiles_y_feriado_configurado(self):
        self.config.descontar_fines_semana = True
        self.config.dias_no_laborales = ['2026-10-06']
        self.config.save()
        periodo = SimpleNamespace(fecha_inicio=date(2026, 10, 5), fecha_fin=date(2026, 10, 9))
        self.assertEqual(calc_esperado(periodo, date(2026, 10, 7)), Decimal('50'))

    def test_inclusion_de_extremos_es_configurable(self):
        self.config.incluir_fecha_inicio = False
        self.config.incluir_fecha_fin = False
        self.config.save()
        periodo = SimpleNamespace(fecha_inicio=date(2026, 10, 5), fecha_fin=date(2026, 10, 7))
        self.assertEqual(calc_esperado(periodo, date(2026, 10, 6)), Decimal('100'))

    def test_semaforo_usa_umbrales_configurados_y_cero_esperado_es_verde(self):
        self.config.umbral_semaforo_verde = Decimal('1.10')
        self.config.umbral_semaforo_amarillo = Decimal('0.50')
        self.config.save()
        self.assertEqual(calc_semaforo(Decimal('100'), Decimal('100')), 'amarillo')
        self.assertEqual(calc_semaforo(Decimal('110'), Decimal('100')), 'verde')
        self.assertEqual(calc_semaforo(Decimal('0'), Decimal('0')), 'verde')

    def test_rechaza_umbrales_inconsistentes(self):
        self.config.umbral_semaforo_verde = Decimal('0.50')
        self.config.umbral_semaforo_amarillo = Decimal('0.60')
        with self.assertRaises(ValidationError):
            self.config.full_clean()

    def test_cache_se_actualiza_al_guardar(self):
        self.assertEqual(obtener_parametros_sgr()['tope_cumplimiento'], Decimal('120'))
        self.config.tope_cumplimiento = Decimal('130')
        self.config.save()
        self.assertEqual(obtener_parametros_sgr()['tope_cumplimiento'], Decimal('130'))
