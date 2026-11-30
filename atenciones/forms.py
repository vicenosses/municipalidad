from django import forms
from django.db.models import Q

from agenda.validaciones import validar_y_formatear_rut
from atenciones.models import AtencionCiudadana
from catalogos.models import SubAtencion, TipoAtencion
from usuarios.sesion import delegaciones_autorizadas, get_delegacion_activa
from usuarios.models import Territorio, Vecino
from usuarios.mixins import obtener_rol
from sgr.models import AporteIndicador, Indicador, Meta
from sgr.aportes import indicadores_para_actividad
from sgr.plazos import dentro_plazo


class IndicadorMetaSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        instancia = getattr(value, 'instance', None)
        if instancia is not None:
            option['attrs']['data-meta-id'] = instancia.meta_id
        return option


class VecinoChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, vecino):
        return f'{vecino.rut} · {vecino.nombres} {vecino.apellidos}'


class AtencionCiudadanaForm(forms.ModelForm):
    vecino_solicitante = VecinoChoiceField(
        label='Vecino solicitante', queryset=Vecino.objects.none(), required=False,
        empty_label='Buscar por RUT o nombre',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    crear_vecino = forms.BooleanField(
        label='El vecino no está registrado; crear sus datos ahora', required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    rut_vecino = forms.CharField(label='RUT del vecino', max_length=20, required=False,
                                 widget=forms.TextInput(attrs={'class': 'form-control'}))
    nombres_vecino = forms.CharField(label='Nombres del vecino', max_length=150, required=False,
                                     widget=forms.TextInput(attrs={'class': 'form-control'}))
    apellidos_vecino = forms.CharField(label='Apellidos del vecino', max_length=150, required=False,
                                       widget=forms.TextInput(attrs={'class': 'form-control'}))
    telefono_vecino = forms.CharField(label='Teléfono (opcional)', max_length=30, required=False,
                                      widget=forms.TextInput(attrs={'class': 'form-control'}))
    correo_vecino = forms.EmailField(label='Correo (opcional)', required=False,
                                     widget=forms.EmailInput(attrs={'class': 'form-control'}))
    direccion_vecino = forms.CharField(label='Dirección (opcional)', max_length=200, required=False,
                                       widget=forms.TextInput(attrs={'class': 'form-control'}))
    plazo_tubo = forms.DateTimeField(label='Fecha y hora límite del tubo', required=False,
        widget=forms.DateTimeInput(attrs={'class': 'form-control', 'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M'),
        input_formats=['%Y-%m-%dT%H:%M'])
    rut_tubo = forms.CharField(label='RUT del solicitante', max_length=20, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    telefono_tubo = forms.CharField(label='Teléfono del solicitante', max_length=30, required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}))
    vincular_meta = forms.BooleanField(label='¿Vincular esta actividad a una meta?', required=False,
                                       widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))
    meta = forms.ModelChoiceField(label='Meta', queryset=Meta.objects.none(), required=False,
                                  widget=forms.Select(attrs={'class': 'form-select'}))
    indicador = forms.ModelChoiceField(label='Indicador de la meta', queryset=Indicador.objects.none(),
                                       required=False, widget=IndicadorMetaSelect(attrs={'class': 'form-select'}),
                                       help_text='Selecciona el indicador que permitirá registrar el aporte de esta actividad.')
    valor_declarado = forms.DecimalField(label='Aporte declarado (si corresponde)', max_digits=12,
                                         decimal_places=2, min_value=0, required=False,
                                         widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}))
    class Meta:
        model = AtencionCiudadana
        fields = [
            'titulo',
            'fecha',
            'tipo_origen',
            'vecino_solicitante',
            'solicitante',
            'origen',
            'territorio',
            'tipo',
            'subatencion',
            'va_al_tubo',
            'avance',
            'apoyo_requerido',
            'resultado',
            'descripcion',
        ]
        widgets = {
            'tipo_origen': forms.RadioSelect(),
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'solicitante': forms.TextInput(attrs={'class': 'form-control'}),
            'origen': forms.TextInput(attrs={'class': 'form-control'}),
            'territorio': forms.Select(attrs={'class': 'form-select'}),
            'tipo': forms.Select(attrs={'class': 'form-select', 'id': 'id_tipo'}),
            'subatencion': forms.Select(attrs={'class': 'form-select', 'id': 'id_subatencion'}),
            'va_al_tubo': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'avance': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 100}),
            'apoyo_requerido': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'resultado': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }

        labels = {'va_al_tubo': '¿Va al tubo?'}

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['avance'].required = False
        if not self.is_bound and not self.instance.pk:
            self.fields['avance'].initial = 0
        self.delegacion_activa = get_delegacion_activa(request) if request else None
        self.es_administrador = bool(request and obtener_rol(request.user) == 'administrador')
        if self.es_administrador:
            delegacion_de_sesion = self.delegacion_activa
            delegaciones = delegaciones_autorizadas(request.user)
            campo_delegacion = forms.ModelChoiceField(
                label='Delegación de la actividad', queryset=delegaciones,
                required=delegacion_de_sesion is None,
                empty_label='Selecciona una delegación',
                widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_delegacion'}),
            )
            if delegacion_de_sesion:
                # Preserve the established session scope; never let a posted
                # delegation widen or redirect an already scoped session.
                campo_delegacion.disabled = True
            else:
                valor = self.data.get('delegacion') if self.is_bound else request.GET.get('delegacion')
                try:
                    seleccionada = delegaciones.filter(pk=valor).first() if valor else None
                except (TypeError, ValueError):
                    seleccionada = None
                if seleccionada:
                    self.delegacion_activa = seleccionada
            campo_delegacion.initial = self.delegacion_activa.pk if self.delegacion_activa else None
            self.fields['delegacion'] = campo_delegacion
        self.fields['vecino_solicitante'].queryset = (
            Vecino.objects.filter(activo=True, territorio__delegacion=self.delegacion_activa)
            .select_related('territorio', 'territorio__delegacion')
            if self.delegacion_activa else Vecino.objects.none()
        )
        self.fields['solicitante'].required = False
        self.fields['tipo_origen'].required = False
        self.fields['tipo_origen'].initial = AtencionCiudadana.TipoOrigen.INTERNA
        self.fields['territorio'].queryset = Territorio.objects.filter(
            delegacion=self.delegacion_activa, activo=True) if self.delegacion_activa else Territorio.objects.none()
        self.fields['territorio'].empty_label = 'Sin territorio registrado'
        fecha_texto = self.data.get(self.add_prefix('fecha')) if self.is_bound else self.initial.get('fecha')
        try:
            fecha = forms.DateField().clean(fecha_texto)
        except forms.ValidationError:
            fecha = None
        indicadores = indicadores_para_actividad(fecha, self.delegacion_activa, request.user) if request else Indicador.objects.none()
        self.fields['meta'].queryset = Meta.objects.filter(pk__in=indicadores.values('meta_id')).distinct()
        self.fields['meta'].empty_label = 'Selecciona una meta'
        self.fields['indicador'].queryset = indicadores
        self.fields['indicador'].empty_label = 'Selecciona un indicador'
        self.fields['indicador'].error_messages['invalid_choice'] = 'Seleccione un indicador de una meta disponible para la fecha y delegación de la actividad.'
        tipos = TipoAtencion.objects.filter(activo=True)
        subatenciones = SubAtencion.objects.filter(
            activo=True,
            tipo__activo=True,
        )
        if self.delegacion_activa:
            scope = (
                Q(es_general=True, delegacion__isnull=True)
                | Q(es_general=False, delegacion=self.delegacion_activa)
            )
        else:
            scope = Q(es_general=True, delegacion__isnull=True)
        self.fields['tipo'].queryset = tipos.filter(scope)
        subatenciones = subatenciones.filter(scope).select_related('tipo', 'delegacion')
        if self.is_bound:
            tipo_id = self.data.get(self.add_prefix('tipo'))
            try:
                tipo = self.fields['tipo'].queryset.filter(pk=tipo_id).first()
            except (TypeError, ValueError):
                tipo = None
            if tipo is not None:
                subatenciones = subatenciones.filter(tipo=tipo)
                if not tipo.es_general:
                    subatenciones = subatenciones.filter(
                        es_general=False,
                        delegacion_id=tipo.delegacion_id,
                    )
        self.fields['subatencion'].queryset = subatenciones

    def clean_avance(self):
        return self.cleaned_data.get('avance') or 0

    def clean_rut_tubo(self):
        return validar_y_formatear_rut(self.cleaned_data['rut_tubo'])

    def clean_rut_vecino(self):
        rut = self.cleaned_data.get('rut_vecino', '').strip()
        return validar_y_formatear_rut(rut) if rut else ''

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get('tipo_origen'):
            cleaned['tipo_origen'] = AtencionCiudadana.TipoOrigen.INTERNA
        if cleaned.get('tipo_origen') == AtencionCiudadana.TipoOrigen.EXTERNA:
            vecino = cleaned.get('vecino_solicitante')
            crear_vecino = cleaned.get('crear_vecino')
            if vecino and crear_vecino:
                self.add_error('crear_vecino', 'Selecciona un vecino existente o crea uno nuevo, no ambas opciones.')
            elif not vecino and not crear_vecino:
                self.add_error('vecino_solicitante', 'Selecciona un vecino o marca que necesitas registrarlo.')
            if crear_vecino:
                for campo in ('rut_vecino', 'nombres_vecino', 'apellidos_vecino'):
                    if not self.data.get(self.add_prefix(campo), '').strip():
                        self.add_error(campo, 'Este dato es obligatorio para registrar al vecino.')
                rut = cleaned.get('rut_vecino')
                if rut:
                    existente = Vecino.objects.filter(rut=rut).select_related('territorio').first()
                    if existente:
                        if self.delegacion_activa and existente.territorio.delegacion_id == self.delegacion_activa.pk:
                            self.add_error('rut_vecino', 'Este RUT ya está registrado. Selecciona al vecino existente.')
                        else:
                            self.add_error('rut_vecino', 'Este RUT ya está registrado; solicita apoyo para habilitarlo en tu delegación.')
                if not cleaned.get('territorio'):
                    self.add_error('territorio', 'Selecciona el territorio para registrar al vecino.')
        if cleaned.get('va_al_tubo') and not cleaned.get('plazo_tubo'):
            self.add_error('plazo_tubo', 'Indique el plazo para ingresar al tubo.')
        plazo = cleaned.get('plazo_tubo')
        if cleaned.get('va_al_tubo') and plazo and cleaned.get('fecha'):
            from django.utils import timezone
            if timezone.localtime(plazo).date() < cleaned['fecha']:
                self.add_error('plazo_tubo', 'El plazo no puede ser anterior a la fecha de la actividad.')
        indicador = cleaned.get('indicador')
        meta = cleaned.get('meta')
        if cleaned.get('vincular_meta') and not meta:
            self.add_error('meta', 'Selecciona la meta que corresponde a la actividad.')
        if cleaned.get('vincular_meta') and not indicador:
            self.add_error('indicador', 'Selecciona un indicador de la meta para registrar su aporte.')
        if meta and not cleaned.get('vincular_meta'):
            self.add_error('vincular_meta', 'Confirma que deseas vincular esta actividad a una meta.')
        if meta and indicador and indicador.meta_id != meta.pk:
            self.add_error('indicador', 'El indicador debe pertenecer a la meta seleccionada.')
        if indicador:
            fecha = cleaned.get('fecha')
            if fecha and not dentro_plazo(fecha):
                self.add_error('indicador', 'La asociación solo se permite durante los primeros 3 días hábiles.')
            if indicador.unidad_medida == Indicador.Unidad.OTRA and cleaned.get('valor_declarado') is None:
                self.add_error('valor_declarado', 'Declare el aporte para esta unidad personalizada.')
        tipo = cleaned.get('tipo')
        sub = cleaned.get('subatencion')
        if tipo:
            if not tipo.activo:
                self.add_error('tipo', 'No se pueden usar categorías inactivas.')
            if not tipo.es_general and (
                self.delegacion_activa is None
                or tipo.delegacion_id != self.delegacion_activa.pk
            ):
                self.add_error('tipo', 'La categoría no pertenece a la delegación activa.')
        if sub:
            if not sub.activo:
                self.add_error('subatencion', 'No se pueden usar subcategorías inactivas.')
            if tipo and sub.tipo_id != tipo.pk:
                self.add_error(
                    'subatencion',
                    'La subcategoría no corresponde a la categoría seleccionada.',
                )
            elif tipo and not tipo.es_general and (
                sub.es_general
                or sub.delegacion_id != tipo.delegacion_id
            ):
                self.add_error(
                    'subatencion',
                    'La subcategoría debe pertenecer a la delegación de la categoría.',
                )
            elif tipo and tipo.es_general and not sub.es_general and (
                self.delegacion_activa is None
                or sub.delegacion_id != self.delegacion_activa.pk
            ):
                self.add_error(
                    'subatencion',
                    'La subcategoría no pertenece a la delegación activa.',
                )
        return cleaned


class AtencionEditarForm(forms.ModelForm):
    """Datos descriptivos que el autor puede corregir durante la revisión."""
    class Meta:
        model = AtencionCiudadana
        fields = ('titulo', 'fecha', 'solicitante', 'territorio', 'descripcion')
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}, format='%Y-%m-%d'),
            'solicitante': forms.TextInput(attrs={'class': 'form-control'}),
            'territorio': forms.Select(attrs={'class': 'form-select'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actividad = self.instance
        self.fields['territorio'].queryset = Territorio.objects.filter(
            Q(activo=True) | Q(pk=actividad.territorio_id), delegacion_id=actividad.delegacion_id,
        ) if actividad.delegacion_id else Territorio.objects.none()
        self.fields['territorio'].empty_label = 'Sin territorio registrado'
        if actividad.pk and (actividad.compromisos.exists() or AporteIndicador.objects.filter(actividad=actividad).exists()):
            self.fields['fecha'].disabled = True
            self.fields['fecha'].help_text = 'No se puede cambiar la fecha mientras existan compromisos o aportes vinculados.'


class AtencionVaAlTuboForm(forms.Form):
    va_al_tubo = forms.ChoiceField(
        label='¿Va al tubo?',
        choices=(('true', 'Sí'), ('false', 'No')),
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )


class FiltroVaAlTuboForm(forms.Form):
    va_al_tubo = forms.ChoiceField(
        label='Va al tubo',
        required=False,
        choices=(
            ('', 'Todas'),
            ('true', 'Va al tubo'),
            ('false', 'No va al tubo'),
        ),
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )
