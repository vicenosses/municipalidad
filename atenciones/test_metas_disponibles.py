from datetime import date

from django.urls import reverse

from sgr.test_aportes import DatosAportesMixin
from usuarios.models import Territorio, Vecino
from django.test import TestCase


class MetasDisponiblesActividadTests(DatosAportesMixin, TestCase):
    def test_fecha_actual_muestra_meta_asignada_y_su_indicador(self):
        self.client.force_login(self.usuarios['funcionario'])
        respuesta = self.client.get(reverse('atenciones:crear'))
        self.assertEqual(respuesta.status_code, 200)
        form = respuesta.context['form']
        self.assertEqual(form.initial['fecha'], date(2026, 10, 26))
        self.assertIn(self.meta_a, form.fields['meta'].queryset)
        self.assertIn(self.indicador_a, form.fields['indicador'].queryset)
        self.assertContains(respuesta, 'Se muestran las metas asignadas a tu usuario')

    def test_verificador_no_puede_crear_actividad_ni_ve_el_boton(self):
        self.client.force_login(self.usuarios['verificador'])
        respuesta = self.client.get(reverse('atenciones:crear'))
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(self.client.post(reverse('atenciones:crear'), {}).status_code, 403)
        listado = self.client.get(reverse('atenciones:lista'))
        self.assertEqual(listado.status_code, 200)
        self.assertNotContains(listado, 'Registrar actividad')

    def test_funcionario_con_asignacion_conserva_el_acceso_a_crear(self):
        self.client.force_login(self.usuarios['funcionario'])
        self.assertEqual(self.client.get(reverse('atenciones:crear')).status_code, 200)

    def test_administrador_ve_el_boton_y_puede_abrir_el_formulario(self):
        self.client.force_login(self.usuarios['administrador'])
        listado = self.client.get(reverse('atenciones:lista'))
        self.assertContains(listado, 'Registrar actividad')
        self.assertEqual(self.client.get(reverse('atenciones:crear')).status_code, 200)

    def test_administrador_global_elige_delegacion_y_ve_sus_vecinos(self):
        territorio = Territorio.objects.create(nombre='Sector admin', delegacion=self.a)
        vecino = Vecino.objects.create(
            rut='12.345.678-5', nombres='Persona', apellidos='Delegación A', territorio=territorio,
        )
        self.client.force_login(self.usuarios['administrador'])
        respuesta = self.client.get(reverse('atenciones:crear'), {'delegacion': self.a.pk})
        self.assertEqual(respuesta.status_code, 200)
        form = respuesta.context['form']
        self.assertEqual(form.delegacion_activa, self.a)
        self.assertIn(vecino, form.fields['vecino_solicitante'].queryset)
        self.assertContains(respuesta, 'Delegación de la actividad')

    def test_roles_de_consulta_no_pueden_crear_actividades(self):
        for rol in ('delegado', 'coordinador', 'verificador'):
            with self.subTest(rol=rol):
                self.client.force_login(self.usuarios[rol])
                self.assertEqual(self.client.get(reverse('atenciones:crear')).status_code, 403)
                self.assertEqual(self.client.get(reverse('atenciones:lista')).status_code, 200)
                self.assertNotContains(self.client.get(reverse('atenciones:lista')), 'Registrar actividad')
