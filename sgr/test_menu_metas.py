from django.test import TestCase
from django.urls import reverse

from sgr.test_metas import DatosMetasMixin


class MenuMetasTests(DatosMetasMixin, TestCase):
    def test_accesos_estan_en_el_menu_y_no_se_repiten_arriba(self):
        for rol in ('administrador', 'delegado', 'coordinador'):
            with self.subTest(rol=rol):
                self.entrar(rol)
                respuesta = self.client.get(reverse('sgr:meta_lista'))
                self.assertContains(respuesta, f'class="dropdown-item" href="{reverse("sgr:meta_lista")}"', count=1)
                self.assertContains(respuesta, f'class="dropdown-item" href="{reverse("sgr:indicador_lista")}"', count=1)
                self.assertContains(respuesta, 'id="menuSGR"')
                self.assertNotContains(respuesta, 'aria-label="Gestión de Resultados"')

    def test_funcionario_no_ve_accesos_de_gestion(self):
        self.entrar('funcionario')
        respuesta = self.client.get(reverse('home'))
        self.assertNotContains(respuesta, f'href="{reverse("sgr:meta_lista")}"')
        self.assertNotContains(respuesta, f'href="{reverse("sgr:indicador_lista")}"')
