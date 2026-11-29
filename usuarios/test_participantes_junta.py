from django.test import Client, TestCase
from django.urls import reverse

from auditoria.models import RegistroAuditoria
from sgr.test_metas import DatosMetasMixin
from usuarios.models import JuntaVecinos, ParticipacionJunta, Territorio, Vecino


class ParticipantesJuntaTests(DatosMetasMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.territorio_a = Territorio.objects.create(nombre='Centro', delegacion=cls.a)
        cls.territorio_b = Territorio.objects.create(nombre='Norte', delegacion=cls.b)
        cls.junta = JuntaVecinos.objects.create(nombre='Junta Centro', territorio=cls.territorio_a)
        cls.ajena = JuntaVecinos.objects.create(nombre='Junta Norte', territorio=cls.territorio_b)
        cls.vecino = Vecino.objects.create(rut='12.345.678-5', nombres='Persona', apellidos='Prueba', territorio=cls.territorio_a)
        cls.vecino_ajeno = Vecino.objects.create(rut='11.111.111-1', nombres='Vecino', apellidos='Norte', territorio=cls.territorio_b)

    def setUp(self):
        self.detalle = reverse('usuarios:comunidad_detalle', args=['juntas', self.junta.pk])
        self.crear = reverse('usuarios:junta_participante_crear', args=[self.junta.pk])
        self.datos = {'vecino': self.vecino.pk, 'dirigente': 'on', 'cargo': 'Secretario',
                      'fecha_incorporacion': '2026-11-10', 'activo': 'on'}

    def test_agregar_desde_junta_y_consultar_detalle(self):
        self.entrar('administrador')
        self.assertContains(self.client.get(self.detalle), 'Agregar participante')
        respuesta = self.client.post(self.crear, dict(self.datos, junta=self.ajena.pk))
        self.assertRedirects(respuesta, self.detalle)
        participacion = ParticipacionJunta.objects.get()
        self.assertEqual(participacion.junta, self.junta)
        self.assertTrue(participacion.dirigente)
        self.assertContains(self.client.get(self.detalle), 'Secretario')
        self.assertTrue(RegistroAuditoria.objects.filter(accion='guardar_comunidad', objeto_id=str(participacion.pk)).exists())

    def test_impide_duplicado_y_vecino_de_otra_delegacion(self):
        self.entrar('administrador')
        ParticipacionJunta.objects.create(vecino=self.vecino, junta=self.junta)
        respuesta = self.client.post(self.crear, self.datos)
        self.assertEqual(respuesta.status_code, 400)
        self.assertContains(respuesta, 'ya está registrado', status_code=400)
        respuesta = self.client.post(self.crear, dict(self.datos, vecino=self.vecino_ajeno.pk))
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(ParticipacionJunta.objects.count(), 1)

    def test_editar_y_cambiar_estado_desde_junta(self):
        participacion = ParticipacionJunta.objects.create(vecino=self.vecino, junta=self.junta)
        self.entrar('administrador')
        editar = reverse('usuarios:junta_participante_editar', args=[self.junta.pk, participacion.pk])
        estado = reverse('usuarios:junta_participante_estado', args=[self.junta.pk, participacion.pk])
        self.assertRedirects(self.client.post(editar, self.datos), self.detalle)
        participacion.refresh_from_db()
        self.assertEqual(participacion.cargo, 'Secretario')
        self.assertRedirects(self.client.post(estado, {'activo': 'false'}), self.detalle)
        participacion.refresh_from_db()
        self.assertFalse(participacion.activo)
        self.assertRedirects(self.client.post(estado, {'activo': 'true'}), self.detalle)
        participacion.refresh_from_db()
        self.assertTrue(participacion.activo)

    def test_lectura_y_escritura_respetan_roles_y_delegacion(self):
        self.entrar('delegado')
        self.assertContains(self.client.get(self.detalle), 'Participantes de la junta')
        self.assertNotContains(self.client.get(self.detalle), 'Agregar participante')
        self.assertEqual(self.client.post(self.crear, self.datos).status_code, 403)
        self.assertEqual(self.client.get(reverse('usuarios:comunidad_detalle', args=['juntas', self.ajena.pk])).status_code, 404)
        self.entrar('funcionario')
        self.assertEqual(self.client.get(self.detalle).status_code, 403)
        self.assertFalse(ParticipacionJunta.objects.exists())

    def test_post_requiere_csrf_y_no_edita_participacion_de_otra_junta(self):
        participacion = ParticipacionJunta.objects.create(vecino=self.vecino_ajeno, junta=self.ajena)
        self.entrar('administrador')
        url = reverse('usuarios:junta_participante_editar', args=[self.junta.pk, participacion.pk])
        self.assertEqual(self.client.post(url, self.datos).status_code, 404)
        protegido = Client(enforce_csrf_checks=True)
        protegido.force_login(self.usuarios['administrador'])
        self.assertEqual(protegido.post(self.crear, self.datos).status_code, 403)

    def test_participaciones_no_aparece_en_menu(self):
        self.entrar('administrador')
        respuesta = self.client.get(self.detalle)
        self.assertNotContains(respuesta, f'href="{reverse("usuarios:comunidad_lista", args=["participaciones"])}"')
