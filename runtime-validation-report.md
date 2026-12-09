# Informe de validación de ejecución

**Generado**: 2026-12-07T10:52:36-03:00
**Proyecto**: `C:\Users\javie\Downloads\Eva_2\municipalidad`

## Resumen

| Etapa | Estado | Código | Resultado |
|---|---|---:|---|
| Comprobación de Django | PASS | 0 | `python manage.py check`; sin problemas de configuración |
| Suite completa | PASS | 0 | `python manage.py test`; 936 pruebas, 1 omitida |
| Pruebas Selenium | PASS | 0 | 9 casos funcionales PT-01 a PT-09; Chrome headless |

**Resultado general**: PASS para los casos funcionales definidos. Las pruebas de estrés/rendimiento no se ejecutaron: la guía no especifica concurrencia ni tiempos objetivo.

## Evidencia

- Suite completa: `python manage.py test --verbosity 1` — `Ran 936 tests`, `OK (skipped=1)`, código 0.
- Casos Selenium: `python manage.py test atenciones.test_selenium_plan evidencias.test_selenium_plan sgr.test_selenium_plan agenda.test_selenium_plan --verbosity 1` — `Ran 9 tests`, `OK`, código 0.
- Verificación inicial de los flujos de fecha: 2 pruebas, `OK`, código 0.
- Django inició el servidor de pruebas integrado y Chrome pudo navegar e interactuar con la aplicación.
- La suite usa una base de datos de pruebas aislada con SQLite; no modifica la base de desarrollo.

## Cobertura Selenium

| Caso | Flujo validado |
|---|---|
| PT-01 | Inicio de sesión válido |
| PT-02 | Rechazo de contraseña incorrecta y reintento válido |
| PT-03 | Registro de actividad y verificación de persistencia |
| PT-04 | Carga de fotografía y asociación a una actividad |
| PT-05 | Aprobación de evidencia por un verificador |
| PT-06 | Consulta de meta asignada y avance |
| PT-07 | Cálculo de meta excluyendo aportes pendientes |
| PT-08 | Creación de compromiso con responsable y plazo |
| PT-09 | Denegación de acceso a gestión de usuarios |

## Entorno y limitaciones

- **Base de datos**: SQLite en la base de pruebas aislada. No se validó MariaDB/MySQL.
- **Docker**: no disponible en el entorno (`docker` no está instalado); la suite usó SQLite.
- **Node.js / Playwright**: Node.js y `npx` no están disponibles. Se ejecutó Selenium con Chrome, la herramienta solicitada para estos casos.
- **Rendimiento**: sin veredicto; faltan umbrales de concurrencia y latencia en la guía.
- Durante la suite aparecieron mensajes de conexiones cerradas del servidor de pruebas al finalizar pruebas del navegador; no hubo fallos y el código de salida fue 0.

## Ejecución local

Con el entorno virtual activo, dependencias instaladas y `DJANGO_SECRET_KEY` configurada en `.env` o en la sesión:

```powershell
python manage.py test
```

Para ejecutar solo Selenium:

```powershell
python manage.py test atenciones.test_selenium_plan evidencias.test_selenium_plan sgr.test_selenium_plan agenda.test_selenium_plan
```
