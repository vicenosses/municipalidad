import os
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

from agenda.models import Compromiso
from atenciones.models import AtencionCiudadana
from catalogos.models import SubAtencion, TipoAtencion
from evidencias.models import Evidencia
from sgr.models import (
    AporteIndicador,
    AsignacionMeta,
    Indicador,
    Meta,
    Periodo,
)
from usuarios.models import Delegacion, Perfil, Rol


class SeleniumSGRTestCase(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        opciones = Options()
        if os.getenv('SELENIUM_HEADLESS', '1').lower() not in ('0', 'false', 'no'):
            opciones.add_argument('--headless=new')
        opciones.add_argument('--window-size=1365,900')
        cls.selenium = webdriver.Chrome(options=opciones)
        cls.selenium.set_page_load_timeout(30)

    @classmethod
    def tearDownClass(cls):
        try:
            if hasattr(cls, 'selenium'):
                cls.selenium.quit()
        finally:
            super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        suffix = uuid4().hex[:8]
        self.delegacion = Delegacion.objects.create(
            codigo=f'E2E-{suffix}',
            nombre=f'Delegación Selenium {suffix}',
        )
        self.roles = {}
        for codigo, nombre in (
            ('funcionario', 'Funcionario'),
            ('verificador', 'Verificador'),
            ('coordinador', 'Coordinador'),
        ):
            self.roles[codigo], _ = Rol.objects.get_or_create(
                codigo=codigo,
                defaults={'nombre': nombre},
            )
        self.funcionario = self.crear_usuario('funcionario', f'e2e-func-{suffix}')
        self.verificador = self.crear_usuario('verificador', f'e2e-verif-{suffix}')
        self.coordinador = self.crear_usuario('coordinador', f'e2e-coord-{suffix}')

        self.tipo = TipoAtencion.objects.create(
            codigo=f'E2E-T-{suffix}',
            nombre=f'Tipo Selenium {suffix}',
        )
        self.subatencion = SubAtencion.objects.create(
            codigo=f'E2E-S-{suffix}',
            nombre=f'Subtipo Selenium {suffix}',
            tipo=self.tipo,
        )
        self.selenium.delete_all_cookies()

    def crear_usuario(self, codigo_rol, username):
        usuario = get_user_model().objects.create_user(
            username=username,
            password='Selenium-Test-2026!',
        )
        perfil, _ = Perfil.objects.get_or_create(usuario=usuario)
        perfil.rol = self.roles[codigo_rol]
        perfil.delegacion = self.delegacion
        perfil.activo = True
        perfil.save()
        perfil.delegaciones.add(self.delegacion)
        return usuario

    def iniciar_sesion(self, usuario, password='Selenium-Test-2026!'):
        login_path = reverse('login')
        self.selenium.get(f'{self.live_server_url}{login_path}')
        self.selenium.find_element(By.ID, 'id_username').send_keys(usuario.username)
        self.selenium.find_element(By.ID, 'id_password').send_keys(password)
        self.selenium.find_element(
            By.CSS_SELECTOR,
            'button[type="submit"]',
        ).click()
        WebDriverWait(self.selenium, 10).until(
            lambda navegador: urlparse(navegador.current_url).path != login_path
        )

    def navegar(self, nombre_url, args=None):
        ruta = reverse(nombre_url, args=args or [])
        self.selenium.get(f'{self.live_server_url}{ruta}')
        return ruta

    def establecer_valor_campo(self, identificador, valor):
        campo = self.selenium.find_element(By.ID, identificador)
        self.selenium.execute_script(
            "arguments[0].value = arguments[1];"
            "arguments[0].dispatchEvent(new Event('input', {bubbles: true}));"
            "arguments[0].dispatchEvent(new Event('change', {bubbles: true}));",
            campo,
            valor,
        )

    def esperar_ruta(self, ruta):
        esperada = ruta if ruta == '/' else ruta.rstrip('/')
        try:
            WebDriverWait(self.selenium, 10).until(
                lambda navegador: (
                    urlparse(navegador.current_url).path
                    if urlparse(navegador.current_url).path == '/'
                    else urlparse(navegador.current_url).path.rstrip('/')
                ) == esperada
            )
        except TimeoutException as error:
            contenido = self.selenium.find_element(By.TAG_NAME, 'body').text
            raise AssertionError(
                f'No se llegó a {esperada}. URL: {self.selenium.current_url}. '
                f'Contenido: {contenido}'
            ) from error

    def crear_actividad(
        self,
        titulo,
        *,
        fecha=None,
        estado=AtencionCiudadana.Estado.REGISTRADA,
        responsable=None,
        creado_por=None,
    ):
        return AtencionCiudadana.objects.create(
            titulo=titulo,
            fecha=fecha or timezone.localdate(),
            solicitante='Vecino de prueba',
            tipo=self.tipo,
            subatencion=self.subatencion,
            descripcion='Actividad de prueba Selenium',
            delegacion=self.delegacion,
            responsable=responsable or self.funcionario,
            creado_por=creado_por or self.funcionario,
            estado=estado,
        )

    @staticmethod
    def imagen_png():
        buffer = BytesIO()
        Image.new('RGB', (4, 4), color=(200, 30, 30)).save(buffer, format='PNG')
        return buffer.getvalue()

    def crear_evidencia(
        self,
        actividad,
        *,
        estado=Evidencia.Estado.PENDIENTE,
        validado_por=None,
    ):
        nombre = f'{uuid4().hex}.png'
        archivo = SimpleUploadedFile(
            nombre,
            self.imagen_png(),
            content_type='image/png',
        )
        return Evidencia.objects.create(
            atencion=actividad,
            descripcion='Evidencia de prueba Selenium',
            archivo=archivo,
            subido_por=self.funcionario,
            estado=estado,
            validado_por=validado_por,
            fecha_validacion=timezone.now() if validado_por else None,
        )

    def archivo_png_temporal(self):
        ruta = Path(self.media_dir.name) / f'{uuid4().hex}.png'
        ruta.write_bytes(self.imagen_png())
        return str(ruta)

    def crear_datos_meta(self):
        periodo = Periodo.objects.create(
            nombre=f'Período Selenium {uuid4().hex[:8]}',
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 12, 31),
            creado_por=self.coordinador,
        )
        meta = Meta.objects.create(
            periodo=periodo,
            delegacion=self.delegacion,
            nombre='Meta Selenium: actividades aprobadas',
            creado_por=self.coordinador,
        )
        indicador = Indicador.objects.create(
            meta=meta,
            nombre='Indicador Selenium: cantidad aprobada',
            unidad_medida=Indicador.Unidad.CANTIDAD,
            sentido=Indicador.Sentido.MAYOR,
            valor_objetivo=2,
            ponderacion=100,
            creado_por=self.coordinador,
        )
        asignacion = AsignacionMeta.objects.create(
            meta=meta,
            funcionario=self.funcionario,
            cantidad_objetivo=2,
            ponderacion=100,
        )
        asignacion.indicadores.add(indicador)

        aprobada = self.crear_actividad(
            'Actividad aprobada Selenium',
            fecha=date(2026, 6, 1),
            estado=AtencionCiudadana.Estado.CERRADA,
        )
        self.crear_evidencia(
            aprobada,
            estado=Evidencia.Estado.APROBADA,
            validado_por=self.verificador,
        )
        AporteIndicador.objects.create(
            actividad=aprobada,
            indicador=indicador,
            estado=AporteIndicador.Estado.CUMPLE,
            valor_declarado=1,
            valor_validado=1,
            validado_por=self.verificador,
            validado_en=timezone.now(),
        )

        pendiente = self.crear_actividad(
            'Actividad pendiente Selenium',
            fecha=date(2026, 6, 2),
            estado=AtencionCiudadana.Estado.EN_PROCESO,
        )
        self.crear_evidencia(pendiente)
        AporteIndicador.objects.create(
            actividad=pendiente,
            indicador=indicador,
            estado=AporteIndicador.Estado.PENDIENTE,
            valor_declarado=1,
        )
        return meta, indicador, asignacion, aprobada, pendiente
