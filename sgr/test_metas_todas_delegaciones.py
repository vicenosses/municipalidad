from django.test import TestCase
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from sgr.models import Meta
from sgr.test_metas import DatosMetasMixin


class MetaTodasDelegacionesTests(DatosMetasMixin, TestCase):
    def setUp(self):
        self.url_crear = reverse('sgr:meta_crear')
        self.datos_crear = {'periodo': self.periodo.pk, 'delegacion': 'todas',
                            'nombre': 'Meta para todas', 'descripcion': 'Descripción común'}

    def test_admin_global_crea_meta_por_delegacion_activa(self):
        self.entrar('administrador')
        self.assertContains(self.client.get(self.url_crear), 'Todas las delegaciones activas')
        respuesta = self.client.post(self.url_crear, self.datos_crear)
        self.assertRedirects(respuesta, reverse('sgr:meta_lista'))
        metas = Meta.objects.filter(nombre='Meta para todas')
        self.assertEqual(set(metas.values_list('delegacion_id', flat=True)), {self.a.pk, self.b.pk})
        self.assertTrue(all(meta.creado_por == self.usuarios['administrador'] for meta in metas))
        self.assertEqual(RegistroAuditoria.objects.filter(accion='crear_meta').count(), 2)

    def test_ignora_delegaciones_inactivas(self):
        self.b.activa = False
        self.b.save(update_fields=['activa'])
        self.entrar('administrador')
        respuesta = self.client.post(self.url_crear, self.datos_crear)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(list(Meta.objects.filter(nombre='Meta para todas').values_list('delegacion_id', flat=True)), [self.a.pk])

    def test_duplicado_en_otra_delegacion_no_crea_nada(self):
        Meta.objects.create(periodo=self.periodo, delegacion=self.b, nombre='Meta para todas')
        self.entrar('administrador')
        respuesta = self.client.post(self.url_crear, self.datos_crear)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.b.nombre)
        self.assertFalse(Meta.objects.filter(nombre='Meta para todas', delegacion=self.a).exists())
        self.assertEqual(RegistroAuditoria.objects.filter(accion='crear_meta').count(), 0)

    def test_delegado_no_puede_crear_en_otras_delegaciones(self):
        self.entrar('delegado')
        self.assertNotContains(self.client.get(self.url_crear), 'Todas las delegaciones activas')
        self.client.post(self.url_crear, self.datos_crear)
        self.assertFalse(Meta.objects.filter(nombre='Meta para todas', delegacion=self.b).exists())

    def test_admin_debe_estar_en_contexto_global(self):
        self.entrar('administrador')
        sesion = self.client.session
        sesion['delegacion_activa_id'] = self.a.pk
        sesion.save()
        self.assertNotContains(self.client.get(self.url_crear), 'Todas las delegaciones activas')
        respuesta = self.client.post(self.url_crear, self.datos_crear)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Meta.objects.filter(nombre='Meta para todas').exists())

    def test_creacion_desde_periodo(self):
        self.entrar('administrador')
        url = reverse('sgr:meta_desde_periodo', args=[self.periodo.pk])
        respuesta = self.client.post(url, self.datos_crear)
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Meta.objects.filter(nombre='Meta para todas', periodo=self.periodo).count(), 2)
