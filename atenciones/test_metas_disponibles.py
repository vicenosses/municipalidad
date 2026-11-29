from datetime import date

from django.urls import reverse

from sgr.test_aportes import DatosAportesMixin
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

    def test_usuario_sin_asignacion_no_ve_meta_y_recibe_orientacion(self):
        self.client.force_login(self.usuarios['verificador'])
        respuesta = self.client.get(reverse('atenciones:crear'))
        self.assertNotIn(self.meta_a, respuesta.context['form'].fields['meta'].queryset)
        self.assertContains(respuesta, 'solicita que te asignen una meta')
