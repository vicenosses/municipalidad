import re

from django.test import override_settings
from django.urls import reverse
from selenium.webdriver.common.by import By

from tests_selenium.base import SeleniumSGRTestCase


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'])
class PlanMetasSeleniumTests(SeleniumSGRTestCase):
    def test_pt_06_funcionario_consulta_meta_asignada_y_avance(self):
        meta, indicador, asignacion, aprobada, pendiente = self.crear_datos_meta()
        self.iniciar_sesion(self.funcionario)
        self.navegar('sgr:mi_asignacion', [asignacion.pk])

        contenido = self.selenium.find_element(By.TAG_NAME, 'body').text
        self.assertIn(meta.nombre, contenido)
        self.assertIn(indicador.nombre, contenido)
        self.assertIn('Actividades que ponderan: 1', contenido)
        self.assertIn(aprobada.titulo, contenido)
        self.assertNotIn(pendiente.titulo, contenido)

    def test_pt_07_calculo_considera_aporte_cumplido_y_omite_pendiente(self):
        meta, indicador, _, _, pendiente = self.crear_datos_meta()
        self.iniciar_sesion(self.coordinador)
        self.navegar('sgr:meta_detalle', [meta.pk])

        filas = self.selenium.find_elements(By.CSS_SELECTOR, 'table tbody tr')
        fila_indicador = next(
            fila for fila in filas if indicador.nombre in fila.text
        )
        celdas = fila_indicador.find_elements(By.TAG_NAME, 'td')
        self.assertGreaterEqual(len(celdas), 4)
        self.assertRegex(celdas[1].text, re.compile(r'\b1\b'))
        self.assertNotIn(pendiente.titulo, self.selenium.find_element(By.TAG_NAME, 'body').text)
