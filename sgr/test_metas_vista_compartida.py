from uuid import uuid4

from django.test import TestCase
from django.urls import reverse

from sgr.models import Meta
from sgr.test_metas import DatosMetasMixin


class VistaMetasCompartidasTests(DatosMetasMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        grupo = uuid4()
        cls.compartida_a = Meta.objects.create(periodo=cls.periodo, delegacion=cls.a, nombre='Meta única compartida', grupo_compartido=grupo)
        cls.compartida_b = Meta.objects.create(periodo=cls.periodo, delegacion=cls.b, nombre='Meta única compartida', grupo_compartido=grupo)

    def test_admin_ve_una_fila_y_puede_abrir_cada_delegacion(self):
        self.entrar('administrador')
        respuesta = self.client.get(reverse('sgr:meta_lista'))
        self.assertContains(respuesta, 'Meta única compartida', count=1)
        self.assertContains(respuesta, 'Todas las delegaciones del grupo')
        for meta in (self.compartida_a, self.compartida_b):
            self.assertContains(respuesta, meta.get_absolute_url())
            self.assertContains(respuesta, reverse('sgr:meta_editar', args=[meta.pk]))

    def test_vista_periodo_tambien_agrupa(self):
        self.entrar('administrador')
        respuesta = self.client.get(self.periodo.get_absolute_url())
        self.assertContains(respuesta, 'Todas las delegaciones del grupo')
        self.assertContains(respuesta, self.compartida_a.get_absolute_url())
        self.assertContains(respuesta, self.compartida_b.get_absolute_url())

    def test_filtro_delegacion_muestra_meta_individual(self):
        self.entrar('administrador')
        respuesta = self.client.get(reverse('sgr:meta_lista'), {'delegacion': self.a.pk})
        self.assertNotContains(respuesta, 'Todas las delegaciones del grupo')
        self.assertContains(respuesta, self.compartida_a.get_absolute_url())
        self.assertNotContains(respuesta, self.compartida_b.get_absolute_url())

    def test_delegado_solo_ve_su_meta(self):
        self.entrar('delegado')
        respuesta = self.client.get(reverse('sgr:meta_lista'))
        self.assertNotContains(respuesta, 'Todas las delegaciones del grupo')
        self.assertContains(respuesta, self.compartida_a.get_absolute_url())
        self.assertNotContains(respuesta, self.compartida_b.get_absolute_url())

    def test_estados_diferentes_se_muestran_sin_ocultar_detalle(self):
        self.compartida_b.activo = False
        self.compartida_b.save()
        self.entrar('administrador')
        respuesta = self.client.get(reverse('sgr:meta_lista'))
        self.assertContains(respuesta, 'Estados diferentes')
        self.assertContains(respuesta, self.compartida_b.get_absolute_url())

    def test_una_meta_renombrada_no_se_agrupa_con_las_demas(self):
        self.compartida_b.nombre = 'Otra meta por decisión local'
        self.compartida_b.save()
        self.entrar('administrador')
        respuesta = self.client.get(reverse('sgr:meta_lista'))
        self.assertNotContains(respuesta, 'Todas las delegaciones del grupo')
        self.assertContains(respuesta, 'Otra meta por decisión local')
