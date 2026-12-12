# Matching Universitario

Plataforma para evaluar compatibilidad y optimizar la asignación de estudiantes a vacantes de prácticas.

## Estado del desarrollo

Las etapas 1 y 2 establecieron la estructura y el esquema relacional. La Etapa 3 implementa autenticación JWT, hash Argon2, control de roles y gestión administrativa básica de usuarios. La Etapa 4 añade CRUD de carreras, competencias y estudiantes, además del registro/revisión de competencias con evidencia. La Etapa 5 incorpora gestión de empresas y vacantes, aislamiento por empresa y validación de requisitos al publicar. La Etapa 6 permite crear, configurar y publicar convocatorias con conjuntos validados de estudiantes y vacantes. La Etapa 7 calcula y persiste análisis deterministas y explicables de compatibilidad por vacante. La Etapa 8 implementa asignación binaria con Pyomo y HiGHS, optimización lexicográfica y ponderada, frontera de Pareto, sensibilidad empírica y comparación de escenarios con pesos personalizados. La Etapa 9 incorpora analítica por convocatoria y exportación CSV desde datos guardados. La Etapa 10 expone el historial auditable de resultados y asignaciones por ejecución. La Etapa 11 incorpora el portal estudiantil y la secuencia auditable estudiante → empresa → confirmación universitaria. La Etapa 12 ofrece un Dashboard con indicadores derivados de la API y acotados por los permisos de cada rol. La Etapa 13 añade ajustes seguros de cuenta.

## Requisitos

- Python 3.11 o superior (compatible con las dependencias actuales).
- Node.js 20 o superior.
- PostgreSQL 16 para desarrollo local o Docker Compose.

## Inicio local

1. Copie `backend\.env.example` a `backend\.env`. Configure `DATABASE_URL` y genere un secreto para `JWT_SECRET_KEY`:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

2. Instale las dependencias, aplique las migraciones y cree el primer administrador:

   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python -m alembic upgrade head
   python -m app.cli create-admin
   ```

3. Inicie la API:

   ```powershell
   uvicorn app.main:app --reload
   ```

4. En otra terminal, instale e inicie el frontend:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

La interfaz estará disponible en `http://localhost:5173` y la documentación OpenAPI en `http://localhost:8000/docs`. El endpoint de salud es `http://localhost:8000/api/health`.

El inicio de sesión acepta el correo institucional o el nombre de usuario. Las cuentas existentes reciben al aplicar la migración un nombre de usuario derivado de su correo; las cuentas nuevas permiten elegirlo desde Usuarios y permisos.

## Docker Compose

Con Docker instalado, copie `.env.example` a `.env`, establezca credenciales locales únicas y ejecute desde la raíz:

```powershell
docker compose up --build
```

Compose exige definir `POSTGRES_PASSWORD` y `JWT_SECRET_KEY` en `.env`; no hay contraseñas predeterminadas en el repositorio. Tras iniciar los contenedores, ejecute `docker compose exec api alembic upgrade head` y `docker compose exec api python -m app.cli create-admin`. Proteja el secreto y no reutilice los valores de ejemplo.

## Despliegue gratuito con Neon y Render

La guía paso a paso para crear la base de datos, aplicar las migraciones, desplegar la API y el frontend y crear el administrador está en [docs/despliegue-neon-render.md](./docs/despliegue-neon-render.md). La guía también explica límites del plan gratuito y cómo tratar los datos de una instalación MySQL anterior.

## Estructura

- `frontend/`: React, TypeScript, Vite y Tailwind CSS.
- `backend/app/api/`: rutas HTTP versionadas.
- `backend/app/core/`: configuración y utilidades transversales.
- `backend/app/database/`: base declarativa y sesiones SQLAlchemy.
- `backend/app/models/`, `schemas/`, `repositories/`, `services/`: dominios separados.
- `backend/app/optimization/`: espacio desacoplado para el modelo Pyomo.
- `backend/alembic/`: migraciones de esquema.
- `docs/`: arquitectura y decisiones de despliegue.

## Funcionalidades académicas (Etapa 4)

Después de iniciar sesión como administrador o coordinador se pueden gestionar carreras en `/careers`, competencias en `/competencies` y estudiantes en `/students`. Las puntuaciones de competencias se registran como pendientes con su evidencia y requieren revisión explícita para quedar verificadas. El promedio y la elegibilidad no se editan desde este módulo.

## Empresas y vacantes (Etapa 5)

Administradores y coordinadores gestionan empresas y crean vacantes. Los administradores pueden además asociar usuarios con rol de empresa a una o más empresas. Los usuarios de empresa solo consultan y actualizan sus empresas asociadas y sus vacantes; sus catálogos de carreras y competencias son de solo lectura. No acceden a expedientes generales; solo ven los datos mínimos de propuestas que el estudiante ya aceptó.

Las vacantes se registran como borradores. Publicarlas requiere carreras y competencias con ponderaciones que sumen exactamente 100 %; cualquier grupo alternativo debe contener al menos dos opciones obligatorias y significa que basta con cumplir una de ellas. La validación y el aislamiento de empresa se aplican también en el backend. Consulte [docs/api.md](./docs/api.md) para contratos y permisos.

## Convocatorias (Etapa 6)

Administradores y coordinadores pueden crear convocatorias en borrador, seleccionar estudiantes activos y vacantes publicadas, y publicarlas cuando incluyan ambos grupos. Una convocatoria publicada no permite cambios de participantes; puede cancelarse. Su membresía no se presenta como resultado de elegibilidad o compatibilidad; los resultados calculados se consultan en el módulo de matching.

## Matching y compatibilidad (Etapa 7)

El módulo `/matching` calcula compatibilidad entre los candidatos activos de una convocatoria y una de sus vacantes. Usa puntuaciones de competencias verificadas, requisitos académicos y reglas de elegibilidad explícitas. Cada ejecución y su explicación quedan guardadas para consulta histórica. Los casos con requisitos sin datos verificables quedan pendientes de revisión manual; no se inventan puntuaciones. El puntaje no es una decisión de contratación ni una asignación optimizada. Consulte [docs/api.md](./docs/api.md) para el alcance exacto del cálculo.

## Optimización de asignaciones (Etapa 8)

El módulo `/optimization`, disponible para administradores y coordinadores, utiliza ejecuciones guardadas de matching como insumo y solo asigna pares con elegibilidad `eligible`. El modelo binario limita a una asignación por estudiante y respeta la capacidad de cada vacante. Permite maximizar cobertura y luego compatibilidad mediante estrategia lexicográfica, o utilizar una suma ponderada normalizada. Las ejecuciones, parámetros, asignaciones y estado del solver quedan persistidos para consulta y auditoría. El solver síncrono acepta hasta 50.000 pares elegibles y un límite de 1 a 120 segundos; una solución factible o interrumpida se identifica con su estado y no se presenta como óptima. Las propuestas son preliminares y no implican aceptación ni decisión final.

El mismo módulo puede calcular la frontera de Pareto entre cantidad de asignaciones y suma de compatibilidad para los datos seleccionados. Se guardan los análisis y sus puntos certificados; un análisis parcial se identifica como incompleto y no crea ni reemplaza asignaciones operativas. Consulte [docs/mathematical-model.md](./docs/mathematical-model.md) para el método y sus límites.

También permite medir cómo cambia la solución al recorrer pesos de cobertura/compatibilidad. El análisis muestra el estado por muestra y se declara completo solo cuando todas las muestras alcanzan optimalidad; es un barrido empírico, no análisis de precios sombra.

## Analítica y reportes (Etapa 9)

Los módulos `/analytics` y `/reports` están disponibles para administradores y coordinadores. La analítica resume las ejecuciones más recientes por vacante, distribuciones de elegibilidad y compatibilidad, además de la última optimización. La página de reportes permite exportar métricas, resultados por vacante y asignaciones propuestas como CSV. Los indicadores declaran qué datos usan y no presentan información sintética como resultados reales.

## Resultados históricos (Etapa 10)

El módulo `/results`, disponible para administradores y coordinadores, permite explorar las ejecuciones de optimización de una convocatoria, paginar el historial y consultar el detalle inmutable de las asignaciones guardadas. También permite la confirmación institucional cuando el estudiante y la empresa aceptaron la propuesta; consultar una propuesta no implica aceptación ni confirmación.

## Portal estudiantil (Etapa 11)

El administrador crea una cuenta con rol estudiante y vincula su correo con el perfil académico correspondiente. En `/my-portal`, el estudiante ve sus datos, actualiza información profesional y declara competencias con evidencia pendiente de revisión; no puede modificar sus datos académicos ni validar sus propias competencias. También puede aceptar o rechazar la propuesta más reciente. Tras la aceptación del estudiante, la empresa vinculada responde en `/company/assignments`; si ambas partes aceptan, el personal universitario confirma en `/results`. Los rechazos no reoptimizan automáticamente. Consulte [docs/user-guide.md](./docs/user-guide.md) para el flujo operativo.

## Reclutamiento bidireccional

Además del flujo institucional de convocatorias y optimización, las empresas asociadas pueden publicar oportunidades desde `/vacancies`, explorar candidatos recomendados y enviar invitaciones. Los estudiantes pueden explorar oportunidades desde `/recruitment/explore`, revisar su compatibilidad, postular y responder invitaciones. La empresa decide sobre postulaciones; una aceptación empresarial y la conformidad del estudiante son necesarias para confirmar una vinculación. Las invitaciones aceptadas por el estudiante esperan confirmación empresarial. Los flujos no requieren aprobación universitaria individual.

Los cupos se reservan durante invitaciones y vinculaciones pendientes, se confirman de manera transaccional y no pueden excederse. La compatibilidad ponderada se comparte con el matching institucional; optimización y puntajes no toman decisiones automáticas. Los estudiantes pueden filtrar por fecha de publicación además de empresa, carrera, modalidad y compatibilidad. La migración `f83d9a1c6b42` permite repetir postulaciones e invitaciones después de estados terminales sin eliminar datos existentes; `e4b7f2a9c613` agrega resumen profesional y fecha de publicación con backfill para oportunidades abiertas. Los endpoints y permisos están descritos en [docs/api.md](./docs/api.md).

## Dashboard operativo (Etapa 12)

La página de inicio muestra conteos reales consultados a la API. Administradores y coordinadores ven convocatorias, estudiantes, empresas activas y vacantes publicadas; las cuentas de empresa solo ven sus empresas y vacantes autorizadas; el estudiante ve métricas de su propio perfil y propuestas. Los errores de consulta se presentan como no disponibles y no se reemplazan por valores ficticios.

## Validación

Desde `backend`: `python -m pytest`

Desde `frontend`: `npm run build`

Para aplicar el esquema a la base configurada en `DATABASE_URL`, desde `backend`: `python -m alembic upgrade head`.

## Demostración universitaria UNAP Puno

Con el backend iniciado y autenticado con el administrador local, desde `backend` puede cargar y reproducir los datos ficticios de Puno:

```powershell
python -u seed_unap_puno_demo.py
```

La demostración crea carreras de ingeniería identificadas como DEMO UNAP Puno, 5 perfiles estudiantiles sintéticos por carrera y 5 organizaciones reales con presencia pública o actividad en Puno, junto con 5 vacantes ficticias, una convocatoria y ejecuciones reales de matching y optimización. Los nombres de estudiantes, correos, puntajes y vacantes son simulados. Las denominaciones empresariales corresponden a organizaciones reales, pero su uso no implica convenio, autorización ni oferta laboral vigente.

## Registro académico UNA Puno con 500 estudiantes

El archivo `registro_500_estudiantes_ingenieria_una_puno.md` contiene un registro académico inventado de 500 estudiantes. Para cargarlo de forma repetible:

```powershell
cd backend
python -u import_unap_registry.py
```

El importador crea las 12 carreras incluidas, los 500 estudiantes, sus promedios y créditos. Los nombres y códigos son los del registro ficticio. No genera competencias ni evidencia: por ello, el matching debe ejecutarse solo después de registrar evaluaciones respaldadas; no se inventan puntajes para convertir perfiles en elegibles.
