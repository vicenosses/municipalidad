from django import forms

from sgr.models import AsignacionMeta, Indicador, Meta, Periodo
from sgr.permisos import metas_visibles
from usuarios.mixins import obtener_rol
from usuarios.models import Delegacion


class AsignacionMetaForm(forms.ModelForm):
    indicadores = forms.ModelMultipleChoiceField(
        label='Indicadores de esta asignación', queryset=Indicador.objects.none(),
        required=False, widget=forms.CheckboxSelectMultiple,
        help_text='Selecciona qué indicadores aportan a la meta de este funcionario durante el período.',
    )

    class Meta:
        model = AsignacionMeta
        fields = ('funcionario', 'indicadores', 'cantidad_objetivo', 'ponderacion', 'observacion')
        widgets = {
            'funcionario': forms.Select(attrs={'class': 'form-select'}),
            'cantidad_objetivo': forms.NumberInput(attrs={'class': 'form-control', 'min': '0.01', 'step': '0.01'}),
            'ponderacion': forms.NumberInput(attrs={'class': 'form-control', 'min': '0.01', 'max': '100', 'step': '0.01'}),
            'observacion': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'activa': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, meta, **kwargs):
        from django.contrib.auth import get_user_model
        super().__init__(*args, **kwargs)
        self.instance.meta = meta
        indicadores = Indicador.objects.filter(meta=meta, activo=True).order_by('nombre', 'pk')
        self.fields['indicadores'].queryset = indicadores
        self.fields['indicadores'].required = indicadores.exists()
        if self.instance.pk and not self.instance.indicadores.exists():
            # Asignaciones anteriores a este campo seguían todos los indicadores de la Meta.
            self.initial['indicadores'] = indicadores
        self.fields['funcionario'].queryset = get_user_model().objects.filter(
            is_active=True, perfil__activo=True, perfil__delegaciones=meta.delegacion,
        ).distinct().order_by('last_name', 'first_name', 'username')
        if self.instance.pk:
            self.fields['funcionario'].disabled = True
        else:
            # Las asignaciones se preparan como borrador y se activan en bloque
            # cuando la ponderación completa del funcionario llega al objetivo.
            self.instance.activa = False
from usuarios.sesion import get_delegacion_activa


class PeriodoForm(forms.ModelForm):
    class Meta:
        model = Periodo
        fields = ('nombre', 'fecha_inicio', 'fecha_fin')
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'fecha_inicio': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control', 'type': 'date',
            }),
            'fecha_fin': forms.DateInput(format='%Y-%m-%d', attrs={
                'class': 'form-control', 'type': 'date',
            }),
        }


class CierrePeriodoForm(forms.Form):
    motivo = forms.CharField(
        label='Motivo',
        min_length=10,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )

    def clean_motivo(self):
        motivo = self.cleaned_data['motivo'].strip()
        if len(motivo) < 10:
            raise forms.ValidationError('El motivo debe contener al menos 10 caracteres.')
        return motivo


class PeriodoFiltroForm(forms.Form):
    estado = forms.ChoiceField(
        label='Estado', required=False,
        choices=(('', 'Todos'), ('activo', 'Activos'), ('inactivo', 'Inactivos')),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    anio = forms.IntegerField(label='Año', required=False, min_value=1, max_value=9999,
                            widget=forms.NumberInput(attrs={'class': 'form-control'}))
    buscar = forms.CharField(label='Buscar por nombre', required=False, max_length=150,
                            widget=forms.TextInput(attrs={'class': 'form-control'}))


class DelegacionMetaChoiceField(forms.ModelChoiceField):
    def to_python(self, value):
        if value == 'todas':
            delegacion = self.queryset.filter(activa=True).order_by('pk').first()
            if delegacion is None:
                raise forms.ValidationError('No hay delegaciones activas disponibles.')
            return delegacion
        return super().to_python(value)


class MetaForm(forms.ModelForm):
    class Meta:
        model = Meta
        fields = ('periodo', 'delegacion', 'nombre', 'descripcion')
        widgets = {
            'periodo': forms.Select(attrs={'class': 'form-select'}),
            'delegacion': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
        }

    def __init__(self, *args, request, periodo_origen=None, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields.pop('periodo')
            self.fields.pop('delegacion')
        else:
            self.fields['periodo'].queryset = Periodo.objects.filter(activo=True)
            delegacion = get_delegacion_activa(request)
            self.todas_delegaciones = False
            if obtener_rol(request.user) == 'administrador' and delegacion is None:
                campo = DelegacionMetaChoiceField(
                    queryset=Delegacion.objects.all(), label='Delegación',
                    widget=forms.Select(attrs={'class': 'form-select'}),
                    help_text='Puede crear una meta independiente para cada delegación activa.',
                )
                campo.choices = [('', '---------'), ('todas', 'Todas las delegaciones activas')] + [
                    (str(item.pk), str(item)) for item in campo.queryset
                ]
                self.fields['delegacion'] = campo
                self.todas_delegaciones = self.is_bound and self.data.get(self.add_prefix('delegacion')) == 'todas'
            if obtener_rol(request.user) == 'administrador' and delegacion is not None:
                self.fields['delegacion'].queryset = Delegacion.objects.filter(pk=delegacion.pk)
                self.fields['delegacion'].initial = delegacion.pk
            if periodo_origen is not None:
                self.instance.periodo = periodo_origen
                self.fields['periodo'].initial = periodo_origen.pk
                self.fields['periodo'].disabled = True
            if obtener_rol(request.user) != 'administrador':
                self.fields.pop('delegacion')
                self.instance.delegacion = get_delegacion_activa(request)


class MetaFiltroForm(forms.Form):
    periodo = forms.ModelChoiceField(
        label='Período', queryset=Periodo.objects.all(), required=False, empty_label='Todos',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    estado = forms.ChoiceField(
        label='Estado', required=False,
        choices=(('', 'Todas'), ('activa', 'Activas'), ('inactiva', 'Inactivas')),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    delegacion = forms.ModelChoiceField(
        label='Delegación', queryset=Delegacion.objects.all(), required=False, empty_label='Todas',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    buscar = forms.CharField(label='Buscar', required=False, max_length=200,
                            widget=forms.TextInput(attrs={'class': 'form-control'}))

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        if obtener_rol(request.user) != 'administrador':
            self.fields.pop('delegacion')
        elif get_delegacion_activa(request) is not None:
            self.fields['delegacion'].queryset = Delegacion.objects.filter(pk=get_delegacion_activa(request).pk)


class MetaParaIndicadorField(forms.ModelChoiceField):
    grupos_validos = None

    def to_python(self, value):
        if isinstance(value, str) and value.startswith('grupo:'):
            meta_id = (self.grupos_validos or {}).get(value)
            if not meta_id:
                raise forms.ValidationError('Seleccione una meta válida.')
            return super().to_python(meta_id)
        return super().to_python(value)


class IndicadorForm(forms.ModelForm):
    motivo_ponderacion = forms.CharField(label='Motivo del cambio de ponderación', required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))
    motivo_objetivo = forms.CharField(label='Motivo del cambio de objetivo', required=False,
                                    widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}))
    class Meta:
        model = Indicador
        fields = ('meta', 'nombre', 'descripcion', 'unidad_medida', 'unidad_personalizada',
                'sentido', 'valor_objetivo', 'ponderacion')
        widgets = {
            'meta': forms.Select(attrs={'class': 'form-select'}),
            'nombre': forms.TextInput(attrs={'class': 'form-control'}),
            'descripcion': forms.Textarea(attrs={'class': 'form-control', 'rows': 4}),
            'unidad_medida': forms.Select(attrs={'class': 'form-select'}),
            'unidad_personalizada': forms.TextInput(attrs={'class': 'form-control'}),
            'sentido': forms.Select(attrs={'class': 'form-select'}),
            'valor_objetivo': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'step': '0.01'}),
            'ponderacion': forms.NumberInput(attrs={'class': 'form-control', 'min': '0.01', 'max': '100', 'step': '0.01'}),
        }
        help_texts = {'unidad_personalizada': 'Obligatoria al elegir Otra. Se ignora para unidades estándar.'}

    def __init__(self, *args, request, meta_origen=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.fields['valor_objetivo'].widget.attrs['min'] = '0.01' if self.instance.activo else '0'
        self.fields['valor_objetivo'].help_text = 'El objetivo debe ser mayor que cero para mantener el Indicador activo.'
        if not self.instance.pk or not self.instance.tiene_vinculaciones:
            self.fields.pop('motivo_objetivo')
            self.fields.pop('motivo_ponderacion')
        self.fields['ponderacion'].widget.attrs['min'] = '0.01' if self.instance.activo else '0'
        if self.instance.pk:
            self.fields.pop('meta')
        else:
            self.fields['meta'].queryset = metas_visibles(request).filter(activo=True, periodo__activo=True)
            self.grupo_compartido = None
            if (meta_origen is None and obtener_rol(request.user) == 'administrador'
                    and get_delegacion_activa(request) is None):
                metas = list(self.fields['meta'].queryset.select_related('periodo', 'delegacion'))
                grupos = {}
                for meta in metas:
                    if meta.grupo_compartido and meta.delegacion.activa:
                        grupos.setdefault(str(meta.grupo_compartido), []).append(meta)
                campo = MetaParaIndicadorField(queryset=self.fields['meta'].queryset,
                    label='Meta', widget=forms.Select(attrs={'class': 'form-select'}))
                campo.grupos_validos = {}
                opciones = [('', '---------')]
                grupos_agregados = set()
                for meta in metas:
                    grupo = str(meta.grupo_compartido) if meta.grupo_compartido else None
                    miembros = grupos.get(grupo, [])
                    if len(miembros) > 1 and meta.delegacion.activa:
                        if grupo in grupos_agregados:
                            continue
                        clave = f'grupo:{grupo}'
                        campo.grupos_validos[clave] = meta.pk
                        opciones.append((clave, f'{meta.nombre} — Todas las delegaciones del grupo — {meta.periodo.nombre}'))
                        grupos_agregados.add(grupo)
                    else:
                        opciones.append((str(meta.pk), f'{meta.nombre} — {meta.delegacion.nombre} — {meta.periodo.nombre}'))
                campo.choices = opciones
                campo.help_text = 'Las metas compartidas crean un indicador por cada delegación activa del grupo.'
                self.fields['meta'] = campo
                valor = self.data.get(self.add_prefix('meta')) if self.is_bound else None
                if valor in campo.grupos_validos:
                    self.grupo_compartido = valor.removeprefix('grupo:')
            else:
                self.fields['meta'].label_from_instance = lambda meta: f'{meta.nombre} — {meta.delegacion.nombre} — {meta.periodo.nombre}'
            if meta_origen is not None:
                self.instance.meta = meta_origen
                self.fields['meta'].initial = meta_origen.pk
                self.fields['meta'].disabled = True

    def clean(self):
        datos = super().clean()
        self.instance._motivo_objetivo = datos.get('motivo_objetivo', '')
        self.instance._actor_objetivo = self.request.user
        self.instance._request_objetivo = self.request
        self.instance._motivo_ponderacion = datos.get('motivo_ponderacion', '')
        self.instance._actor_ponderacion = self.request.user
        self.instance._request_ponderacion = self.request
        return datos


class IndicadorFiltroForm(MetaFiltroForm):
    meta = forms.ModelChoiceField(label='Meta', queryset=Meta.objects.none(), required=False,
                                empty_label='Todas', widget=forms.Select(attrs={'class': 'form-select'}))
    unidad = forms.ChoiceField(label='Unidad', required=False,
                               choices=(('', 'Todas'), *Indicador.Unidad.choices),
                            widget=forms.Select(attrs={'class': 'form-select'}))

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, request=request, **kwargs)
        self.fields['meta'].queryset = metas_visibles(request)
        self.fields['estado'].choices = (('', 'Todos'), ('activo', 'Activos'), ('inactivo', 'Inactivos'))
