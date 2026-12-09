from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from agenda.models import Compromiso
from usuarios.models import Delegacion, Rol
from catalogos.models import TipoAtencion, SubAtencion
from atenciones.models import AtencionCiudadana


class CompromisosDesdeActividadTests(TestCase):
    def setUp(self):
        self.delegacion = Delegacion.objects.create(nombre='Centro')
        self.funcionario = self.usuario('funcionario', 'responsable')
        self.verificador = self.usuario('verificador', 'verificador')
        self.compromiso = Compromiso.objects.create(titulo='Prueba', responsable=self.funcionario, delegacion=self.delegacion, fecha_hora=timezone.now() + timedelta(days=3))

    def usuario(self, rol, nombre):
        user = User.objects.create_user(username=nombre, password='Clave123!')
        perfil = user.perfil
        perfil.rol, _ = Rol.objects.get_or_create(codigo=rol, defaults={'nombre': rol})
        perfil.delegacion = self.delegacion
        perfil.save()
        perfil.delegaciones.add(self.delegacion)
        return user

    def test_actividad_con_tubo_exige_plazo_y_crea_compromiso(self):
        tipo = TipoAtencion.objects.create(codigo='TIP-PRUEBA', nombre='Tipo')
        sub = SubAtencion.objects.create(nombre='Sub', tipo=tipo)
        self.client.force_login(self.funcionario)
        data = {'titulo': 'Solicitud', 'fecha': timezone.localdate().isoformat(), 'solicitante': 'Vecino', 'tipo': tipo.pk, 'subatencion': sub.pk, 'descripcion': 'Solicitud vecinal', 'va_al_tubo': 'on'}
        respuesta = self.client.post(reverse('atenciones:crear'), data)
        self.assertContains(respuesta, 'Indique el plazo para ingresar al tubo.')
        self.funcionario.perfil.rut = '12.345.678-5'
        self.funcionario.perfil.save(update_fields=['rut'])
        data['plazo_tubo'] = timezone.localtime(timezone.now() + timedelta(days=2)).strftime('%Y-%m-%dT%H:%M')
        respuesta = self.client.post(reverse('atenciones:crear'), data)
        self.assertEqual(respuesta.status_code, 302)
        actividad = AtencionCiudadana.objects.get(titulo='Solicitud')
        self.assertTrue(actividad.va_al_tubo)
        self.assertEqual(actividad.compromisos.get().rut_solicitante, '12.345.678-5')
        self.assertEqual(actividad.compromisos.get().telefono_solicitante, '')
        self.assertEqual(actividad.compromisos.count(), 1)
