def datos_contacto_solicitante(atencion, usuario):
    """Obtiene los datos ya registrados para el solicitante de la actividad."""
    vecino = atencion.vecino_solicitante
    if vecino is not None:
        return vecino.rut, vecino.telefono

    perfil = getattr(usuario, 'perfil', None)
    return getattr(perfil, 'rut', '') or '', ''
