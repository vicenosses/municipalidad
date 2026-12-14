from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, FormView, ListView

from atenciones.models import AtencionCiudadana
from atenciones.models import HistorialEstadoActividad
from auditoria.utils import registrar_auditoria
from agenda.models import Compromiso
from evidencias.forms import (
    EvidenciaAtencionForm,
    EvidenciaFiltroForm,
    EvidenciaForm,
    ValidacionEvidenciaForm,
)
from evidencias.models import Evidencia
from evidencias.permisos import puede_agregar_evidencia, puede_validar_evidencia
from usuarios.mixins import RolRequiredMixin, obtener_rol
from usuarios.sesion import get_delegacion_activa


User = get_user_model()


def evidencias_visibles(request):
    qs = Evidencia.objects.select_related(
        'atencion__creado_por',
        'atencion__delegacion',
        'compromiso__creado_por',
        'compromiso__delegacion',
        'subido_por',
        'validado_por',
    )
    rol = obtener_rol(request.user)
    delegacion = get_delegacion_activa(request)
    if rol == 'administrador' and delegacion is None:
        return qs
    if delegacion is None:
        return qs.none()
    en_delegacion = qs.filter(
        Q(atencion__delegacion=delegacion)
        | Q(compromiso__delegacion=delegacion)
    )
    if rol in ('administrador', 'delegado', 'coordinador', 'verificador'):
        return en_delegacion.distinct()
    if rol == 'funcionario':
        return en_delegacion.filter(
            Q(atencion__delegacion=delegacion, atencion__responsable=request.user)
            | Q(compromiso__delegacion=delegacion, compromiso__responsable=request.user)
            | Q(subido_por=request.user)
        ).distinct()
    return qs.none()


class EvidenciaListView(LoginRequiredMixin, ListView):
    model = Evidencia
    template_name = 'evidencias/lista.html'
    context_object_name = 'evidencias'
    paginate_by = 24

    def get_queryset(self):
        qs = evidencias_visibles(self.request)
        self.filtro = EvidenciaFiltroForm(
            self.request.GET or None,
            subidores=User.objects.filter(
                pk__in=qs.values_list('subido_por_id', flat=True).distinct()
            ).order_by('username'),
        )
        if self.filtro.is_valid():
            datos = self.filtro.cleaned_data
            if datos.get('q'):
                qs = qs.filter(
                    Q(descripcion__icontains=datos['q'])
                    | Q(identificador__icontains=datos['q'])
                    | Q(codigo_respaldo__icontains=datos['q'])
                )
            if datos.get('estado'):
                qs = qs.filter(estado=datos['estado'])
            if datos.get('origen') == 'atencion':
                qs = qs.filter(atencion__isnull=False)
            elif datos.get('origen') == 'agenda':
                qs = qs.filter(compromiso__isnull=False)
            if datos.get('subido_por'):
                qs = qs.filter(subido_por=datos['subido_por'])
            if datos.get('desde'):
                qs = qs.filter(fecha_subida__date__gte=datos['desde'])
            if datos.get('hasta'):
                qs = qs.filter(fecha_subida__date__lte=datos['hasta'])
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filtro'] = getattr(self, 'filtro', EvidenciaFiltroForm())
        context['puede_subir'] = obtener_rol(self.request.user) in (
            'administrador', 'delegado', 'coordinador', 'funcionario', 'verificador'
        )
        context['evidencias_validables'] = {
            evidencia.pk
            for evidencia in context['evidencias']
            if puede_validar_evidencia(self.request, evidencia)
        }
        context['puede_eliminar'] = obtener_rol(self.request.user) == 'administrador'
        return context


class EvidenciaDetailView(LoginRequiredMixin, DetailView):
    model = Evidencia
    template_name = 'evidencias/detalle.html'
    context_object_name = 'evidencia'

    def get_queryset(self):
        return evidencias_visibles(self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['puede_validar'] = puede_validar_evidencia(self.request, self.object)
        context['puede_reemplazar'] = (self.object.atencion_id and self.object.estado == Evidencia.Estado.RECHAZADA and not hasattr(self.object, 'reemplazo') and puede_agregar_evidencia(self.request, self.object.atencion))
        context['puede_eliminar'] = obtener_rol(self.request.user) == 'administrador'
        return context


class EvidenciaReemplazoView(LoginRequiredMixin, View):
    def get_evidencia(self, request, pk):
        evidencia = get_object_or_404(evidencias_visibles(request), pk=pk, estado=Evidencia.Estado.RECHAZADA, atencion__isnull=False)
        if not puede_agregar_evidencia(request, evidencia.atencion) or hasattr(evidencia, 'reemplazo'):
            raise Http404
        return evidencia

    def get(self, request, pk):
        evidencia = self.get_evidencia(request, pk)
        return render(request, 'evidencias/reemplazar.html', {'form': EvidenciaAtencionForm(), 'evidencia': evidencia})

    @transaction.atomic
    def post(self, request, pk):
        evidencia = self.get_evidencia(request, pk)
        form = EvidenciaAtencionForm(request.POST, request.FILES)
        if form.is_valid():
            archivos = form.cleaned_data['archivos']
            if len(archivos) != 1:
                form.add_error('archivos', 'Seleccione un archivo para reemplazar esta evidencia.')
            else:
                nueva = Evidencia.objects.create(atencion=evidencia.atencion, reemplaza=evidencia,
                    descripcion=form.cleaned_data['descripcion'], subido_por=request.user, archivo=archivos[0])
                registrar_auditoria(request, 'reemplazar', nueva, f'Reemplazo de evidencia {evidencia.identificador}')
                messages.success(request, 'Evidencia de reemplazo enviada para validación.')
                return redirect('atenciones:detalle', pk=evidencia.atencion_id)
        return render(request, 'evidencias/reemplazar.html', {'form': form, 'evidencia': evidencia})


class EvidenciaCreateView(RolRequiredMixin, CreateView):
    form_class = EvidenciaForm
    template_name = 'evidencias/form.html'
    success_url = reverse_lazy('evidencias:lista')
    roles_permitidos = ('administrador', 'delegado', 'coordinador', 'funcionario', 'verificador')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        return kwargs

    def form_valid(self, form):
        registro = form.cleaned_data.get('atencion') or form.cleaned_data.get('compromiso')
        if not puede_agregar_evidencia(self.request, registro):
            raise Http404
        form.instance.subido_por = self.request.user
        response = super().form_valid(form)
        registrar_auditoria(
            self.request,
            'crear',
            form.instance,
            f'Subida de evidencia {form.instance.codigo_respaldo}',
        )
        messages.success(
            self.request,
            f'Evidencia cargada. Código de respaldo: {form.instance.codigo_respaldo}',
        )
        return response


class EvidenciaAtencionCreateView(LoginRequiredMixin, FormView):
    form_class = EvidenciaAtencionForm
    template_name = 'evidencias/atencion_form.html'

    def get_atencion(self):
        if not hasattr(self, '_atencion'):
            atencion = get_object_or_404(AtencionCiudadana, pk=self.kwargs['pk'])
            if not puede_agregar_evidencia(self.request, atencion):
                raise Http404
            self._atencion = atencion
        return self._atencion

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['atencion'] = self.get_atencion()
        context['max_image_mb'] = getattr(settings, 'EVIDENCIA_MAX_IMAGE_MB', 10)
        context['max_video_mb'] = getattr(settings, 'EVIDENCIA_MAX_VIDEO_MB', 100)
        context['max_batch_mb'] = getattr(settings, 'EVIDENCIA_MAX_BATCH_MB', 250)
        return context

    def form_valid(self, form):
        atencion = self.get_atencion()
        evidencias = []
        with transaction.atomic():
            for archivo in form.cleaned_data['archivos']:
                evidencia = Evidencia(
                    atencion=atencion,
                    descripcion=form.cleaned_data['descripcion'],
                    subido_por=self.request.user,
                    estado=Evidencia.Estado.PENDIENTE,
                    archivo=archivo,
                )
                evidencia.save()
                evidencias.append(evidencia)
                registrar_auditoria(
                    self.request,
                    'crear',
                    evidencia,
                    f'Evidencia {evidencia.identificador} agregada a atención {atencion.pk}',
                )
        messages.success(self.request, f'Se agregaron {len(evidencias)} evidencias pendientes.')
        return redirect('atenciones:detalle', pk=atencion.pk)


class EvidenciaCompromisoCreateView(LoginRequiredMixin, FormView):
    form_class = EvidenciaAtencionForm
    template_name = 'evidencias/atencion_form.html'

    def get_compromiso(self):
        return get_object_or_404(
            Compromiso.objects.select_related('responsable', 'delegacion'),
            pk=self.kwargs['pk'],
        )

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        compromiso = self.get_compromiso()
        if not puede_agregar_evidencia(request, compromiso):
            raise Http404
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['compromiso'] = self.get_compromiso()
        context['max_image_mb'] = getattr(settings, 'EVIDENCIA_MAX_IMAGE_MB', 10)
        context['max_video_mb'] = getattr(settings, 'EVIDENCIA_MAX_VIDEO_MB', 100)
        context['max_batch_mb'] = getattr(settings, 'EVIDENCIA_MAX_BATCH_MB', 250)
        return context

    def form_valid(self, form):
        compromiso = self.get_compromiso()
        with transaction.atomic():
            evidencias = [
                Evidencia.objects.create(
                    compromiso=compromiso,
                    descripcion=form.cleaned_data['descripcion'],
                    subido_por=self.request.user,
                    archivo=archivo,
                )
                for archivo in form.cleaned_data['archivos']
            ]
            for evidencia in evidencias:
                registrar_auditoria(
                    self.request,
                    'crear',
                    evidencia,
                    f'Evidencia {evidencia.identificador} agregada al compromiso {compromiso.pk}',
                )
        messages.success(self.request, f'Se agregaron {len(evidencias)} evidencias pendientes.')
        return redirect('agenda:detalle', pk=compromiso.pk)


class EvidenciaArchivoView(LoginRequiredMixin, View):
    """Entrega archivos después de verificar permisos en cada solicitud."""

    def get(self, request, pk):
        evidencia = get_object_or_404(
            Evidencia.objects.select_related(
                'atencion', 'compromiso', 'subido_por'
            ),
            pk=pk,
        )
        if not self.puede_ver(request, evidencia):
            raise Http404
        try:
            archivo = evidencia.archivo.open('rb')
        except FileNotFoundError as error:
            raise Http404 from error
        extension = evidencia.archivo.name.rsplit('.', 1)[-1].lower()
        respuesta = FileResponse(
            archivo,
            as_attachment=False,
            filename=f'{evidencia.identificador}.{extension}',
            content_type=evidencia.content_type,
        )
        respuesta['X-Content-Type-Options'] = 'nosniff'
        respuesta['Cache-Control'] = 'private, no-store'
        return respuesta

    @staticmethod
    def puede_ver(request, evidencia):
        return evidencias_visibles(request).filter(pk=evidencia.pk).exists()


class EvidenciaValidarView(RolRequiredMixin, View):
    roles_permitidos = ('administrador', 'delegado', 'verificador')

    def get_evidencia(self, request, pk):
        return get_object_or_404(evidencias_visibles(request), pk=pk)

    def contexto(self, request, evidencia, form, aporte_form=None):
        from sgr.aportes import pendientes_validacion
        from sgr.forms_aportes import ValidacionAporteForm
        aporte = pendientes_validacion(request).filter(actividad_id=evidencia.atencion_id).first() if evidencia.atencion_id else None
        if aporte and aporte_form is None:
            aporte_form = ValidacionAporteForm(prefix='aporte', initial={'version': aporte.version})
        return {'evidencia': evidencia, 'form': form, 'aporte': aporte, 'aporte_form': aporte_form}

    def get(self, request, pk):
        evidencia = self.get_evidencia(request, pk)
        if not puede_validar_evidencia(request, evidencia):
            raise Http404
        form = ValidacionEvidenciaForm(initial={'comentario': evidencia.comentario_validacion})
        return render(request, 'evidencias/validar.html', self.contexto(request, evidencia, form))

    def post(self, request, pk):
        from sgr.aportes import pendientes_validacion
        from sgr.forms_aportes import ValidacionAporteForm
        evidencia = self.get_evidencia(request, pk)
        if not puede_validar_evidencia(request, evidencia):
            if evidencia.estado != Evidencia.Estado.PENDIENTE:
                messages.error(request, 'Esta evidencia ya fue validada.')
                return redirect('evidencias:lista')
            raise Http404
        form = ValidacionEvidenciaForm(request.POST)
        accion = request.POST.get('accion')
        if accion not in ('aprobar', 'rechazar'):
            messages.error(request, 'Acción de validación no válida.')
            return redirect('evidencias:validar', pk=pk)
        aporte_form = None
        aporte = pendientes_validacion(request).filter(actividad_id=evidencia.atencion_id).first() if evidencia.atencion_id else None
        if request.POST.get('evaluar_aporte'):
            if not aporte:
                messages.error(request, 'El aporte ya no está disponible para revisión. Recargue la página.')
                return redirect('evidencias:validar', pk=pk)
            aporte_form = ValidacionAporteForm(request.POST, prefix='aporte')
        if not form.is_valid() or (aporte_form is not None and not aporte_form.is_valid()):
            return render(request, 'evidencias/validar.html', self.contexto(request, evidencia, form, aporte_form))
        try:
            self.guardar_decisiones(request, evidencia, form, accion, aporte, aporte_form)
        except ValidationError as error:
            evidencia.refresh_from_db()
            if evidencia.estado != Evidencia.Estado.PENDIENTE:
                messages.error(request, 'Esta evidencia ya fue validada.')
                return redirect('evidencias:lista')
            form.add_error(None, ' '.join(error.messages))
            return render(request, 'evidencias/validar.html', self.contexto(request, evidencia, form, aporte_form))
        messages.success(request, 'Evidencia revisada.' + (' Aporte revisado.' if aporte_form else ''))
        return redirect('evidencias:lista')

    @transaction.atomic
    def guardar_decisiones(self, request, evidencia, form, accion, aporte, aporte_form):
        from sgr.aportes import validar_aporte
        from sgr.models import AporteIndicador
        from sgr.periodos import validar_periodo_abierto

        registro = evidencia.atencion or evidencia.compromiso
        fecha_registro = (
            registro.fecha
            if isinstance(registro, AtencionCiudadana)
            else registro.fecha_hora
        )
        validar_periodo_abierto(
            fecha_registro,
            'No se puede validar evidencia de un período cerrado.',
        )
        if aporte_form and accion == 'rechazar' and aporte_form.cleaned_data['estado'] in (
                AporteIndicador.Estado.CUMPLE, AporteIndicador.Estado.APROBADA_NO_PONDERA):
            raise ValidationError('No puede aprobar el aporte al rechazar esta evidencia.')
        evidencia.comentario_validacion = form.cleaned_data.get('comentario', '')
        evidencia.validado_por = request.user
        evidencia.fecha_validacion = timezone.now()
        evidencia.estado = (
            Evidencia.Estado.APROBADA if accion == 'aprobar' else Evidencia.Estado.RECHAZADA
        )
        actualizadas = Evidencia.objects.filter(pk=evidencia.pk, estado=Evidencia.Estado.PENDIENTE).update(
            comentario_validacion=evidencia.comentario_validacion,
            validado_por=evidencia.validado_por,
            fecha_validacion=evidencia.fecha_validacion,
            estado=evidencia.estado,
        )
        if actualizadas != 1:
            raise ValidationError('Esta evidencia ya fue validada por otro usuario.')
        if evidencia.atencion_id:
            actividad = AtencionCiudadana.objects.select_for_update().get(pk=evidencia.atencion_id)
            puede_cerrar = actividad.puede_cerrar_por_evidencias()
            anterior = actividad.estado
            if puede_cerrar and actividad.activo:
                actividad.estado = AtencionCiudadana.Estado.CERRADA
            elif evidencia.estado == Evidencia.Estado.RECHAZADA and actividad.activo:
                actividad.estado = AtencionCiudadana.Estado.EN_PROCESO
            if actividad.estado != anterior:
                actividad.save(update_fields=['estado'])
                HistorialEstadoActividad.objects.create(actividad=actividad, estado_anterior=anterior,
                    estado_nuevo=actividad.estado, actor=request.user, fecha_hora=timezone.now(),
                    motivo='Actualización automática por validación de evidencia')
                if anterior == AtencionCiudadana.Estado.CERRADA:
                    from sgr.aportes import reiniciar_por_reapertura
                    reiniciar_por_reapertura(request, actividad)
                registrar_auditoria(request, 'cambiar_estado', actividad, f'Estado actualizado por evidencia: {actividad.get_estado_display()}')
        if aporte_form:
            estado = aporte_form.cleaned_data['estado']
            if estado in (AporteIndicador.Estado.CUMPLE, AporteIndicador.Estado.APROBADA_NO_PONDERA) and not actividad.puede_cerrar_por_evidencias():
                raise ValidationError('Antes de aprobar el aporte, corrija las evidencias rechazadas pendientes.')
            validar_aporte(request, aporte.pk, **aporte_form.cleaned_data)
        registrar_auditoria(
            request,
            'validar',
            evidencia,
            f'Evidencia {evidencia.codigo_respaldo} {evidencia.get_estado_display().lower()}',
        )
