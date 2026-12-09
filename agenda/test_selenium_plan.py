from datetime import timedelta

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select

from agenda.models import Compromiso
from tests_selenium.base import SeleniumSGRTestCase


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'])
class PlanAgendaSeleniumTests(SeleniumSGRTestCase):
    def test_pt_08_crea_compromiso_con_responsable_y_plazo(self):
        self.iniciar_sesion(self.funcionario)
        self.navegar('agenda:crear')
        titulo = 'Compromiso Selenium PT-08'
        plazo = timezone.localtime(timezone.now() + timedelta(days=5)).strftime(
            '%Y-%m-%dT%H:%M'
        )

        self.selenium.find_element(By.ID, 'id_titulo').send_keys(titulo)
        self.selenium.find_element(By.ID, 'id_descripcion').send_keys(
            'Compromiso de prueba con responsable y fecha límite.'
        )
        self.establecer_valor_campo('id_fecha_hora', plazo)
        Select(self.selenium.find_element(By.ID, 'id_responsable')).select_by_value(
            str(self.funcionario.pk)
        )
        self.selenium.find_element(
            By.XPATH,
            "//button[@type='submit' and normalize-space()='Registrar compromiso']",
        ).click()

        self.esperar_ruta(reverse('agenda:lista'))
        compromiso = Compromiso.objects.get(titulo=titulo)
        self.assertEqual(compromiso.responsable, self.funcionario)
        self.assertEqual(compromiso.creado_por, self.funcionario)
        self.assertGreater(compromiso.fecha_hora, timezone.now())
        self.navegar('agenda:detalle', [compromiso.pk])
        contenido = self.selenium.find_element(By.TAG_NAME, 'body').text
        self.assertIn(titulo, contenido)
        self.assertIn(self.funcionario.username, contenido)
