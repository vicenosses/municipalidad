from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from selenium.webdriver.common.by import By

from atenciones.models import AtencionCiudadana
from evidencias.models import Evidencia
from tests_selenium.base import SeleniumSGRTestCase


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'])
class PlanEvidenciasSeleniumTests(SeleniumSGRTestCase):
    def test_pt_04_carga_fotografia_y_la_asocia_a_una_actividad(self):
        actividad = self.crear_actividad('Actividad para evidencia Selenium')
        self.iniciar_sesion(self.funcionario)
        self.navegar('evidencias:atencion_crear', [actividad.pk])

        self.selenium.find_element(By.ID, 'id_descripcion').send_keys(
            'Fotografía adjunta desde Selenium'
        )
        self.selenium.find_element(By.ID, 'id_archivos').send_keys(
            self.archivo_png_temporal()
        )
        self.selenium.find_element(
            By.XPATH,
            "//button[@type='submit' and normalize-space()='Subir evidencia']",
        ).click()

        self.esperar_ruta(reverse('atenciones:detalle', args=[actividad.pk]))
        evidencia = Evidencia.objects.get(atencion=actividad)
        self.assertEqual(evidencia.estado, Evidencia.Estado.PENDIENTE)
        self.assertEqual(evidencia.subido_por, self.funcionario)
        self.assertTrue(evidencia.archivo.storage.exists(evidencia.archivo.name))
        self.assertIn(actividad.titulo, self.selenium.find_element(By.TAG_NAME, 'body').text)

    def test_pt_05_verificador_aprueba_evidencia_y_registra_la_decision(self):
        actividad = self.crear_actividad(
            'Actividad revisión Selenium',
            estado=AtencionCiudadana.Estado.EN_PROCESO,
        )
        evidencia = self.crear_evidencia(actividad)
        self.iniciar_sesion(self.verificador)
        self.navegar('evidencias:validar', [evidencia.pk])
        self.assertIn(
            'Validación de jefatura',
            self.selenium.find_element(By.TAG_NAME, 'body').text,
        )

        self.selenium.find_element(By.ID, 'id_comentario').send_keys(
            'Evidencia verificada en la prueba automatizada.'
        )
        self.selenium.find_element(
            By.CSS_SELECTOR,
            "button[name='accion'][value='aprobar']",
        ).click()
        self.esperar_ruta(reverse('evidencias:lista'))

        evidencia.refresh_from_db()
        self.assertEqual(evidencia.estado, Evidencia.Estado.APROBADA)
        self.assertEqual(evidencia.validado_por, self.verificador)
        self.assertEqual(
            evidencia.comentario_validacion,
            'Evidencia verificada en la prueba automatizada.',
        )
        self.assertIn(
            'Evidencia revisada',
            self.selenium.find_element(By.TAG_NAME, 'body').text,
        )
