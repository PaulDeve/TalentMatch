# Arquitectura inicial

## Límites de componentes

El navegador usa la aplicación React y consume una API REST FastAPI. Los endpoints delegan reglas de negocio a servicios; estos consultan persistencia mediante SQLAlchemy y usarán el paquete de optimización sin acoplarlo a rutas HTTP. PostgreSQL conserva entidades y ejecuciones trazables.

```text
React + TypeScript
        | HTTP /api
FastAPI (auth / api -> services -> repositories)
        |                         |
SQLAlchemy / PostgreSQL     optimization service (Pyomo + HiGHS)
```

## Organización por responsabilidad

- `api`: transporte, validación de entrada y códigos HTTP.
- `schemas`: contratos Pydantic.
- `services`: reglas del dominio.
- `repositories`: acceso a datos.
- `models`: entidades SQLAlchemy.
- `services/optimization.py`: formulación matemática Pyomo, solver HiGHS, persistencia e interpretación del estado.
- `analytics` y `reports`: cálculo reproducible y formatos de salida.
- `core`: configuración y errores compartidos.
- `security`: hash de contraseñas, emisión/verificación JWT y dependencias de autorización por rol.

La optimización se ejecuta actualmente de forma síncrona con un límite de tamaño y tiempo configurado; cada ejecución completa se persiste con parámetros, solver, estado y asignaciones para consulta histórica. Las etapas 1 a 3 crearon los límites, el endpoint de salud, las entidades persistentes y la base de autenticación/roles; las etapas 4 a 6 añadieron el CRUD académico, la revisión de evidencias, empresas, vacantes, autorización por asociación de empresa y gestión del ciclo de convocatorias. La Etapa 7 aporta una evaluación determinista de compatibilidad por vacante y persiste instantáneas explicables en `matching_runs`. La Etapa 8 usa esas instantáneas como entrada de un modelo de asignación binaria Pyomo/HiGHS y persiste análisis de Pareto, sensibilidad y comparación de escenarios ponderados, con estados de optimalidad y separados de las asignaciones operativas. La Etapa 9 agrega estadísticas a partir de las últimas instantáneas por convocatoria y expone una respuesta que el frontend utiliza para visualizaciones y exportación CSV. La Etapa 10 incorpora una vista paginada de solo lectura para explorar ejecuciones de optimización y sus asignaciones históricas. La Etapa 11 incluye el portal estudiantil y la secuencia auditable de aceptación del estudiante, respuesta de la empresa y confirmación universitaria, con exclusión de parejas rechazadas en futuras optimizaciones manuales. La Etapa 13 incorpora cambio de contraseña con invalidación de tokens previos.

## Configuración

La configuración se lee de variables de entorno y `.env` local, excluido del control de versiones. En despliegue, se deben inyectar secretos por el gestor de configuración del entorno. CORS debe restringirse a los orígenes reales.

## Decisiones para etapas siguientes

- PostgreSQL 16 y SQLAlchemy 2 como persistencia.
- Alembic como única vía de evolución del esquema.
- Pyomo encapsulado en servicios de optimización, con solver y estado registrados por ejecución.
- No generar datos de producción de ejemplo ni métricas ficticias.
- Las respuestas de salud no revelan credenciales ni datos de conexión.
