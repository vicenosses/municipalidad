from uuid import uuid4
from importlib import import_module

from django.apps import apps
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from sgr.models import Indicador, Meta
from sgr.test_metas import DatosMetasMixin


class IndicadoresCompartidosTests(DatosMetasMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.grupo = uuid4()
        cls.ma = Meta.objects.create(periodo=cls.periodo, delegacion=cls.a, nombre='Meta compartida', grupo_compartido=cls.grupo)
        cls.mb = Meta.objects.create(periodo=cls.periodo, delegacion=cls.b, nombre='Meta compartida', grupo_compartido=cls.grupo)

    def setUp(self):
        self.url = reverse('sgr:indicador_crear')
        self.datos = {'meta': f'grupo:{self.grupo}', 'nombre': 'Indicador común',
                      'descripcion': 'Prueba', 'unidad_medida': 'cantidad',
                      'sentido': 'mayor', 'valor_objetivo': '10', 'ponderacion': '20'}

    def test_muestra_una_opcion_y_crea_indicadores_independientes(self):
        self.entrar('administrador')
        respuesta = self.client.get(self.url)
        self.assertEqual(respuesta.status_code, 200)
        opciones = list(respuesta.context['form'].fields['meta'].choices)
        self.assertEqual(sum(1 for valor, _ in opciones if str(valor) == f'grupo:{self.grupo}'), 1)
        self.assertFalse(any(str(valor) in {str(self.ma.pk), str(self.mb.pk)} for valor, _ in opciones))
        respuesta = self.client.post(self.url, self.datos)
        self.assertRedirects(respuesta, reverse('sgr:indicador_lista'))
        self.assertEqual(set(Indicador.objects.filter(nombre='Indicador común').values_list('meta_id', flat=True)), {self.ma.pk, self.mb.pk})
        self.assertEqual(RegistroAuditoria.objects.filter(accion='crear_indicador').count(), 2)

    def test_si_una_meta_tiene_conflicto_no_guarda_ninguna(self):
        Indicador.objects.create(meta=self.mb, nombre='Indicador común', unidad_medida='cantidad', sentido='mayor', valor_objetivo=10)
        self.entrar('administrador')
        respuesta = self.client.post(self.url, self.datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.b.nombre)
        self.assertFalse(Indicador.objects.filter(meta=self.ma, nombre='Indicador común').exists())
        self.assertEqual(RegistroAuditoria.objects.filter(accion='crear_indicador').count(), 0)

    def test_delegado_no_puede_enviar_grupo_global(self):
        self.entrar('delegado')
        self.assertNotContains(self.client.get(self.url), 'Todas las delegaciones del grupo')
        respuesta = self.client.post(self.url, self.datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Indicador.objects.filter(nombre='Indicador común').exists())

    def test_mismo_nombre_sin_grupo_sigue_separado(self):
        individual = Meta.objects.create(periodo=self.periodo, delegacion=self.a, nombre='Otra meta')
        self.entrar('administrador')
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, f'Otra meta — {self.a.nombre}')
        self.assertIn(str(individual.pk), [str(valor) for valor, _ in respuesta.context['form'].fields['meta'].choices])

    def test_reconoce_metas_anteriores_solo_si_se_crearon_juntas_para_todas(self):
        datos = dict(periodo=self.periodo, nombre='Lote anterior', descripcion='Igual', creado_por=self.usuarios['administrador'])
        anterior_a = Meta.objects.create(delegacion=self.a, **datos)
        anterior_b = Meta.objects.create(delegacion=self.b, **datos)
        individual = Meta.objects.create(periodo=self.periodo, delegacion=self.a, nombre='Sin grupo', creado_por=self.usuarios['administrador'])
        migracion = import_module('sgr.migrations.0011_meta_grupo_compartido')
        class Editor:
            connection = connection
        migracion.vincular_metas_creadas_juntas(apps, Editor())
        anterior_a.refresh_from_db()
        anterior_b.refresh_from_db()
        individual.refresh_from_db()
        self.assertIsNotNone(anterior_a.grupo_compartido)
        self.assertEqual(anterior_a.grupo_compartido, anterior_b.grupo_compartido)
        self.assertIsNone(individual.grupo_compartido)
