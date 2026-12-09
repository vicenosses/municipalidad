from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

from atenciones.models import AtencionCiudadana
from tests_selenium.base import SeleniumSGRTestCase


@override_settings(ALLOWED_HOSTS=['localhost', '127.0.0.1', 'testserver'])
class PlanAtencionesSeleniumTests(SeleniumSGRTestCase):
    def test_pt_01_inicio_de_sesion_con_credenciales_validas(self):
        self.iniciar_sesion(self.funcionario)

        self.assertNotEqual(self.selenium.current_url, f'{self.live_server_url}{reverse("login")}')
        self.assertTrue(self.selenium.find_elements(By.LINK_TEXT, 'Inicio'))

    def test_pt_02_rechaza_credenciales_incorrectas_y_permite_reintentar(self):
        login_path = reverse('login')
        self.selenium.get(f'{self.live_server_url}{login_path}')
        self.selenium.find_element(By.ID, 'id_username').send_keys(self.funcionario.username)
        self.selenium.find_element(By.ID, 'id_password').send_keys('Contraseña-incorrecta!')
        self.selenium.find_element(By.CSS_SELECTOR, 'button[type="submit"]').click()

        alerta = WebDriverWait(self.selenium, 10).until(
            lambda navegador: navegador.find_element(By.CSS_SELECTOR, '.alert-danger')
        )
        self.assertTrue(alerta.text.strip())
        self.assertEqual(self.selenium.current_url, f'{self.live_server_url}{login_path}')

        self.selenium.find_element(By.ID, 'id_password').clear()
        self.selenium.find_element(By.ID, 'id_password').send_keys('Selenium-Test-2026!')
        self.selenium.find_element(By.CSS_SELECTOR, 'button[type="submit"]').click()
        WebDriverWait(self.selenium, 10).until(
            lambda navegador: navegador.current_url != f'{self.live_server_url}{login_path}'
        )
        self.assertTrue(self.selenium.find_elements(By.LINK_TEXT, 'Inicio'))

    def test_pt_03_registra_actividad_y_verifica_persistencia(self):
        self.iniciar_sesion(self.funcionario)
        ruta_formulario = self.navegar('atenciones:crear')
        self.assertIn('/atenciones/nueva/', ruta_formulario)
        titulo = 'Actividad Selenium PT-03'

        self.selenium.find_element(By.ID, 'id_titulo').send_keys(titulo)
        self.establecer_valor_campo(
            'id_fecha',
            timezone.localdate().isoformat(),
        )
        Select(self.selenium.find_element(By.ID, 'id_tipo')).select_by_value(
            str(self.tipo.pk)
        )
        Select(self.selenium.find_element(By.ID, 'id_subatencion')).select_by_value(
            str(self.subatencion.pk)
        )
        self.selenium.find_element(By.ID, 'id_descripcion').send_keys(
            'Registro automatizado de actividad municipal.'
        )
        self.selenium.find_element(
            By.XPATH,
            "//button[@type='submit' and normalize-space()='Registrar']",
        ).click()

        ruta_lista = reverse('atenciones:lista')
        self.esperar_ruta(ruta_lista)
        actividad = AtencionCiudadana.objects.get(titulo=titulo)
        self.assertEqual(actividad.estado, AtencionCiudadana.Estado.REGISTRADA)
        self.assertEqual(actividad.responsable, self.funcionario)
        self.navegar('atenciones:detalle', [actividad.pk])
        self.assertIn(titulo, self.selenium.find_element(By.TAG_NAME, 'body').text)

    def test_pt_09_usuario_sin_permiso_no_accede_a_gestion_de_usuarios(self):
        self.iniciar_sesion(self.funcionario)
        self.navegar('usuarios:lista')

        WebDriverWait(self.selenium, 10).until(
            lambda navegador: 'No tiene permisos' in navegador.find_element(
                By.TAG_NAME, 'body'
            ).text
        )
        self.assertIn(
            'No tiene permisos',
            self.selenium.find_element(By.TAG_NAME, 'body').text,
        )
