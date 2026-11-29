from datetime import date
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from auditoria.utils import registrar_auditoria
from sgr.forms import (
    AsignacionMetaForm, CierrePeriodoForm, MetaFiltroForm, MetaForm,
    PeriodoFiltroForm, PeriodoForm,
)
from sgr.asignaciones import activar_planificacion, aportes_asignacion, calcular_resultado_asignacion
from sgr.models import AsignacionMeta, HistorialCierrePeriodo, Meta, Periodo
from sgr.ponderaciones import calcular_resultado_meta
from sgr.preparacion_cierre import crear_snapshot_cierre, diagnosticar_periodo
from sgr.permisos import ROLES_ESTADO_META, ROLES_METAS, indicadores_visibles, metas_visibles, puede_crear_meta
from usuarios.mixins import RolRequiredMixin, obtener_rol
from usuarios.sesion import get_delegacion_activa
from usuarios.models import Delegacion


class PeriodoConsultaMixin(RolRequiredMixin):
    roles_permitidos = ('administrador', 'delegado', 'coordinador')
    model = Periodo

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['puede_administrar'] = obtener_rol(self.request.user) == 'administrador'
        return context


class PeriodoListView(PeriodoConsultaMixin, ListView):
    template_name = 'sgr/periodos/lista.html'
    context_object_name = 'periodos'
    paginate_by = 50

    def get_queryset(self):
        qs = Periodo.objects.select_related('creado_por').order_by('-activo', '-fecha_inicio', '-pk')
        self.filtro = PeriodoFiltroForm(self.request.GET or None)
        if not self.filtro.is_bound:
            return qs
        if not self.filtro.is_valid():
            return qs.none()
        datos = self.filtro.cleaned_data
        if datos['estado']:
            qs = qs.filter(activo=datos['estado'] == 'activo')
        if datos['anio']:
            anio = datos['anio']
            qs = qs.filter(fecha_inicio__lte=date(anio, 12, 31),
                           fecha_fin__gte=date(anio, 1, 1))
        if datos['buscar']:
            qs = qs.filter(nombre__icontains=datos['buscar'])
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = self.filtro
        parametros = self.request.GET.copy()
        parametros.pop('page', None)
        context['query_params'] = parametros.urlencode()
        return context


class PeriodoDetailView(PeriodoConsultaMixin, DetailView):
    template_name = 'sgr/periodos/detalle.html'
    context_object_name = 'periodo'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        metas = metas_visibles(self.request).filter(periodo=self.object).order_by('-activo', 'nombre', 'pk')
        context['metas'] = agrupar_metas_compartidas(metas, self.request)
        context['puede_crear_meta'] = self.object.activo and puede_crear_meta(self.request)
        context['puede_estado_meta'] = obtener_rol(self.request.user) in ROLES_ESTADO_META
        if obtener_rol(self.request.user) == 'administrador' and get_delegacion_activa(self.request) is None:
            context['revision_cierre'] = diagnosticar_periodo(self.object)
        return context


class PeriodoExportarRevisionView(RolRequiredMixin, View):
    roles_permitidos = ('administrador',)
    http_method_names = ['get']

    def get(self, request, pk):
        if get_delegacion_activa(request) is not None:
            raise PermissionDenied('Seleccione el contexto global para revisar el período completo.')
        periodo = get_object_or_404(Periodo, pk=pk)
        from sgr.exportacion_cierre import exportar_revision_cierre
        return exportar_revision_cierre(periodo)


class PeriodoGuardarMixin(RolRequiredMixin):
    roles_permitidos = ('administrador',)
    model = Periodo
    form_class = PeriodoForm
    template_name = 'sgr/periodos/formulario.html'

    def form_valid(self, form):
        nuevo = form.instance.pk is None
        if nuevo:
            form.instance.creado_por = self.request.user
        try:
            with transaction.atomic():
                respuesta = super().form_valid(form)
                registrar_auditoria(
                    self.request, 'crear_periodo' if nuevo else 'editar_periodo', self.object,
                    f'Se {"creó" if nuevo else "editó"} el período "{self.object.nombre}" '
                    f'({self.object.fecha_inicio:%d/%m/%Y} - {self.object.fecha_fin:%d/%m/%Y}).',
                )
        except ValidationError as error:
            form.add_error(None, ' '.join(error.messages))
            return self.form_invalid(form)
        messages.success(self.request, 'Período guardado correctamente.')
        return respuesta


class PeriodoCreateView(PeriodoGuardarMixin, CreateView):
    pass


class PeriodoUpdateView(PeriodoGuardarMixin, UpdateView):
    pass


class PeriodoEstadoView(RolRequiredMixin, View):
    roles_permitidos = ('administrador',)
    http_method_names = ['post']

    def post(self, request, pk):
        with transaction.atomic():
            periodo = get_object_or_404(Periodo.objects.select_for_update(), pk=pk)
            valor = request.POST.get('activo')
            if valor not in ('true', 'false'):
                messages.error(request, 'Seleccione un estado válido.')
                return redirect(periodo)
            activo = valor == 'true'
            if periodo.activo == activo:
                return redirect(periodo)
            if periodo.cerrado and activo:
                messages.error(request, 'Use la acción de reapertura autorizada para activar un período cerrado.')
                return redirect(periodo)
            periodo.activo = activo
            try:
                periodo.save()
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return redirect(periodo)
            registrar_auditoria(
                request, 'activar_periodo' if activo else 'desactivar_periodo', periodo,
                f'Se {"activó" if activo else "desactivó"} el período "{periodo.nombre}" '
                f'({periodo.fecha_inicio:%d/%m/%Y} - {periodo.fecha_fin:%d/%m/%Y}).',
            )
        messages.success(request, 'Estado del período actualizado.')
        return redirect(periodo)


class CerrarPeriodoView(RolRequiredMixin, View):
    roles_permitidos = ('administrador',)
    http_method_names = ['post']

    def post(self, request, pk):
        form = CierrePeriodoForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Indique un motivo de al menos 10 caracteres para cerrar el período.')
            return redirect('sgr:periodo_detalle', pk=pk)
        with transaction.atomic():
            periodo = get_object_or_404(Periodo.objects.select_for_update(), pk=pk)
            if periodo.cerrado or not periodo.activo:
                messages.error(request, 'Solo se puede cerrar formalmente un período activo y abierto.')
                return redirect(periodo)
            snapshot = crear_snapshot_cierre(periodo)
            periodo.cerrado = True
            periodo.activo = False
            periodo.cerrado_en = timezone.now()
            periodo.cerrado_por = request.user
            periodo.cierre_snapshot = snapshot
            periodo.save()
            HistorialCierrePeriodo.objects.create(
                periodo=periodo,
                accion=HistorialCierrePeriodo.Accion.CERRAR,
                motivo=form.cleaned_data['motivo'].strip(),
                usuario=request.user,
                snapshot=snapshot,
            )
            registrar_auditoria(
                request, 'cerrar_periodo', periodo,
                f'Cierre formal del período "{periodo.nombre}". '
                f'Motivo: {form.cleaned_data["motivo"].strip()}',
            )
        messages.success(request, 'Período cerrado y resultados congelados.')
        return redirect(periodo)


class ReabrirPeriodoView(RolRequiredMixin, View):
    roles_permitidos = ('administrador',)
    http_method_names = ['post']

    def post(self, request, pk):
        form = CierrePeriodoForm(request.POST)
        if not form.is_valid():
            messages.error(request, 'Indique un motivo de al menos 10 caracteres para reabrir el período.')
            return redirect('sgr:periodo_detalle', pk=pk)
        with transaction.atomic():
            periodo = get_object_or_404(Periodo.objects.select_for_update(), pk=pk)
            if not periodo.cerrado:
                messages.error(request, 'El período no está cerrado.')
                return redirect(periodo)
            periodo.cerrado = False
            periodo.activo = True
            periodo.cerrado_en = None
            periodo.cerrado_por = None
            try:
                periodo.save()
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return redirect(periodo)
            HistorialCierrePeriodo.objects.create(
                periodo=periodo,
                accion=HistorialCierrePeriodo.Accion.REABRIR,
                motivo=form.cleaned_data['motivo'].strip(),
                usuario=request.user,
                snapshot=periodo.cierre_snapshot,
            )
            registrar_auditoria(
                request, 'reabrir_periodo', periodo,
                f'Reapertura autorizada del período "{periodo.nombre}". '
                f'Motivo: {form.cleaned_data["motivo"].strip()}',
            )
        messages.success(request, 'Período reabierto; se registró la autorización y se habilitaron sus datos.')
        return redirect(periodo)


def agrupar_metas_compartidas(queryset, request):
    """Agrupa únicamente conjuntos completos visibles en el contexto global."""
    if obtener_rol(request.user) != 'administrador' or get_delegacion_activa(request) is not None:
        return queryset
    metas = list(queryset)
    grupos = {meta.grupo_compartido for meta in metas if meta.grupo_compartido}
    if not grupos:
        return metas
    completas = {}
    for meta in metas_visibles(request).filter(grupo_compartido__in=grupos):
        completas.setdefault(meta.grupo_compartido, []).append(meta)
    filtradas = {}
    for meta in metas:
        if meta.grupo_compartido:
            filtradas.setdefault(meta.grupo_compartido, []).append(meta)
    agrupables = {}
    for grupo, miembros in filtradas.items():
        todos = completas[grupo]
        if (len(miembros) > 1 and {m.pk for m in miembros} == {m.pk for m in todos}
                and len({(m.periodo_id, m.nombre) for m in todos}) == 1):
            agrupables[grupo] = sorted(todos, key=lambda m: (m.delegacion.nombre.casefold(), m.pk))
    resultado = []
    procesados = set()
    for meta in metas:
        grupo = meta.grupo_compartido
        if grupo not in agrupables:
            resultado.append(meta)
        elif grupo not in procesados:
            meta.delegaciones_compartidas = agrupables[grupo]
            estados = {miembro.activo for miembro in meta.delegaciones_compartidas}
            meta.estado_compartido = next(iter(estados)) if len(estados) == 1 else None
            resultado.append(meta)
            procesados.add(grupo)
    return resultado


class MetaConsultaMixin(RolRequiredMixin):
    roles_permitidos = ROLES_METAS
    model = Meta

    def get_queryset(self):
        return metas_visibles(self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['puede_crear_meta'] = puede_crear_meta(self.request)
        context['puede_estado_meta'] = obtener_rol(self.request.user) in ROLES_ESTADO_META
        return context


class MetaListView(MetaConsultaMixin, ListView):
    template_name = 'sgr/metas/lista.html'
    context_object_name = 'metas'
    paginate_by = 50

    def get_queryset(self):
        qs = super().get_queryset().order_by('-activo', '-periodo__fecha_inicio', 'nombre', 'pk')
        self.filtro = MetaFiltroForm(self.request.GET or None, request=self.request)
        if not self.filtro.is_bound:
            return agrupar_metas_compartidas(qs, self.request)
        if not self.filtro.is_valid():
            return qs.none()
        datos = self.filtro.cleaned_data
        if datos['periodo']:
            qs = qs.filter(periodo=datos['periodo'])
        if datos['estado']:
            qs = qs.filter(activo=datos['estado'] == 'activa')
        if datos.get('delegacion'):
            qs = qs.filter(delegacion=datos['delegacion'])
        if datos['buscar']:
            qs = qs.filter(Q(nombre__icontains=datos['buscar']) | Q(descripcion__icontains=datos['buscar']))
        return agrupar_metas_compartidas(qs, self.request)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['form'] = self.filtro
        parametros = self.request.GET.copy()
        parametros.pop('page', None)
        context['query_params'] = parametros.urlencode()
        return context


class MetaDetailView(MetaConsultaMixin, DetailView):
    template_name = 'sgr/metas/detalle.html'
    context_object_name = 'meta'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['resultado_meta'] = calcular_resultado_meta(self.object)
        context['indicadores'] = sorted((fila.indicador for fila in context['resultado_meta'].indicadores), key=lambda indicador: not indicador.activo)
        context['puede_crear_indicador'] = (
            self.object.activo and self.object.periodo.activo and puede_crear_meta(self.request)
        )
        context['puede_estado_indicador'] = obtener_rol(self.request.user) in ROLES_ESTADO_META
        context['resultados_asignaciones'] = [calcular_resultado_asignacion(asignacion)
            for asignacion in self.object.asignaciones.select_related('funcionario', 'meta__periodo').prefetch_related('indicadores')]
        return context


class AsignacionMetaView(RolRequiredMixin, View):
    roles_permitidos = ROLES_METAS

    def dispatch(self, request, *args, **kwargs):
        self.meta = get_object_or_404(metas_visibles(request), pk=kwargs['meta_pk'])
        if not self.meta.activo or not self.meta.periodo.activo:
            raise PermissionDenied('La meta y el período deben estar activos.')
        self.asignacion = None
        if kwargs.get('asignacion_pk'):
            self.asignacion = get_object_or_404(AsignacionMeta, pk=kwargs['asignacion_pk'], meta=self.meta)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        form = AsignacionMetaForm(meta=self.meta, instance=self.asignacion)
        return render(request, 'sgr/metas/asignacion.html', {'form': form, 'meta': self.meta})

    def post(self, request, *args, **kwargs):
        anterior = None
        if self.asignacion:
            anterior = (f'objetivo: {self.asignacion.cantidad_objetivo}; '
                        f'ponderación: {self.asignacion.ponderacion}%; activa: {self.asignacion.activa}; '
                        f'indicadores: {", ".join(self.asignacion.indicadores.values_list("nombre", flat=True)) or "todos (asignación histórica)"}')
        form = AsignacionMetaForm(request.POST, meta=self.meta, instance=self.asignacion)
        if form.is_valid():
            try:
                with transaction.atomic():
                    asignacion = form.save()
                    indicadores = list(asignacion.indicadores.values_list('nombre', flat=True))
                    registrar_auditoria(request, 'guardar_asignacion_meta', asignacion,
                        f'Meta: {self.meta}; funcionario: {asignacion.funcionario}; '
                        f'objetivo: {asignacion.cantidad_objetivo}; ponderación: {asignacion.ponderacion}%; '
                        f'activa: {asignacion.activa}; indicadores seleccionados: {", ".join(indicadores) or "todos (compatibilidad histórica)"}. '
                        f'Valor anterior: {anterior or "nueva asignación"}.')
            except ValidationError as error:
                form.add_error(None, ' '.join(error.messages))
            else:
                messages.success(request, 'Asignación guardada correctamente.')
                return redirect(self.meta)
        return render(request, 'sgr/metas/asignacion.html', {'form': form, 'meta': self.meta}, status=400)


class ActivarPlanificacionView(RolRequiredMixin, View):
    roles_permitidos = ROLES_METAS
    http_method_names = ['post']

    def post(self, request, periodo_pk, funcionario_pk):
        periodo = get_object_or_404(Periodo, pk=periodo_pk, activo=True, cerrado=False)
        asignaciones = AsignacionMeta.objects.filter(
            funcionario_id=funcionario_pk, meta__periodo=periodo,
        )
        ids = set(asignaciones.values_list('meta_id', flat=True))
        ids_visibles = set(metas_visibles(request).filter(pk__in=ids).values_list('pk', flat=True))
        if not ids or ids != ids_visibles:
            raise PermissionDenied('No puede activar asignaciones fuera de su alcance territorial.')
        from django.contrib.auth import get_user_model
        funcionario = get_object_or_404(get_user_model(), pk=funcionario_pk)
        try:
            pendientes, esperado = activar_planificacion(funcionario, periodo)
        except ValidationError as error:
            messages.error(request, ' '.join(error.messages))
            return redirect(Meta.objects.get(pk=min(ids)))
        for asignacion in pendientes:
            registrar_auditoria(
                request, 'activar_asignacion_meta', asignacion,
                f'Planificación activada para {funcionario} en {periodo}. '
                f'Ponderación: {asignacion.ponderacion}%; suma esperada: {esperado}%.',
            )
        messages.success(request, f'Planificación activada con ponderación total de {esperado}%.')
        return redirect(Meta.objects.get(pk=min(ids)))


class MiAsignacionDetalleView(LoginRequiredMixin, View):
    def get(self, request, pk):
        delegacion = get_delegacion_activa(request)
        asignacion = get_object_or_404(AsignacionMeta.objects.select_related('meta__periodo'),
            pk=pk, funcionario=request.user, activa=True, meta__delegacion=delegacion)
        return render(request, 'sgr/metas/mi_asignacion.html', {
            'resultado': calcular_resultado_asignacion(asignacion),
            'aportes': aportes_asignacion(asignacion),
        })


class MetaGuardarMixin(MetaConsultaMixin):
    form_class = MetaForm
    template_name = 'sgr/metas/formulario.html'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        kwargs['periodo_origen'] = self.get_periodo_origen()
        return kwargs

    def get_periodo_origen(self):
        if 'periodo_pk' not in self.kwargs:
            return None
        periodo = get_object_or_404(Periodo, pk=self.kwargs['periodo_pk'])
        if not periodo.activo:
            raise PermissionDenied('El período está inactivo.')
        return periodo

    def form_valid(self, form):
        nuevo = form.instance.pk is None
        if nuevo:
            form.instance.creado_por = self.request.user
        try:
            with transaction.atomic():
                respuesta = super().form_valid(form)
                registrar_auditoria(
                    self.request, 'crear_meta' if nuevo else 'editar_meta', self.object,
                    f'Se {"creó" if nuevo else "editó"} la meta "{self.object.nombre}" para el '
                    f'período "{self.object.periodo}" en la delegación "{self.object.delegacion}".',
                )
        except ValidationError as error:
            form.add_error(None, ' '.join(error.messages))
            return self.form_invalid(form)
        messages.success(self.request, 'Meta guardada correctamente.')
        return respuesta


class MetaCreateView(MetaGuardarMixin, CreateView):
    def test_func(self):
        return super().test_func() and puede_crear_meta(self.request)

    def form_valid(self, form):
        if not getattr(form, 'todas_delegaciones', False):
            return super().form_valid(form)
        try:
            with transaction.atomic():
                periodo = Periodo.objects.select_for_update().get(pk=form.cleaned_data['periodo'].pk)
                delegaciones = list(Delegacion.objects.select_for_update().filter(activa=True).order_by('pk'))
                if not delegaciones:
                    raise ValidationError('No hay delegaciones activas disponibles.')
                grupo_compartido = uuid4()
                for delegacion in delegaciones:
                    meta = Meta(periodo=periodo, delegacion=delegacion,
                                nombre=form.cleaned_data['nombre'],
                                descripcion=form.cleaned_data['descripcion'], creado_por=self.request.user,
                                grupo_compartido=grupo_compartido)
                    try:
                        meta.save()
                    except ValidationError as error:
                        raise ValidationError(f'{delegacion.nombre}: {" ".join(error.messages)}') from error
                    registrar_auditoria(self.request, 'crear_meta', meta,
                        f'Se creó la meta "{meta.nombre}" para el período "{periodo}" en la delegación "{delegacion}".')
        except ValidationError as error:
            form.add_error(None, ' '.join(error.messages))
            return self.form_invalid(form)
        messages.success(self.request, f'Meta creada para {len(delegaciones)} delegaciones activas.')
        return redirect('sgr:meta_lista')


class MetaUpdateView(MetaGuardarMixin, UpdateView):
    def get_object(self, queryset=None):
        meta = super().get_object(queryset)
        if not meta.periodo.activo:
            raise PermissionDenied('Reactive el período antes de modificar sus Metas.')
        return meta


class MetaEstadoView(MetaConsultaMixin, View):
    roles_permitidos = ROLES_ESTADO_META
    http_method_names = ['post']

    def post(self, request, pk):
        with transaction.atomic():
            meta = get_object_or_404(self.get_queryset(), pk=pk)
            if not meta.periodo.activo:
                raise PermissionDenied('Reactive el período antes de modificar sus Metas.')
            valor = request.POST.get('activo')
            if valor not in ('true', 'false'):
                messages.error(request, 'Seleccione un estado válido.')
                return redirect(meta)
            activo = valor == 'true'
            if meta.activo == activo:
                return redirect(meta)
            meta.activo = activo
            try:
                meta.save()
            except ValidationError as error:
                messages.error(request, ' '.join(error.messages))
                return redirect(meta)
            registrar_auditoria(
                request, 'activar_meta' if activo else 'desactivar_meta', meta,
                f'Se {"activó" if activo else "desactivó"} la meta "{meta.nombre}" para el '
                f'período "{meta.periodo}" en la delegación "{meta.delegacion}".',
            )
        messages.success(request, 'Estado de la Meta actualizado.')
        return redirect(meta)
