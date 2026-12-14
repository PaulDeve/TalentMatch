# API REST (fundamentos)

FastAPI publica el esquema OpenAPI y Swagger UI en `/docs`. La ruta de salud implementada es `GET /api/health`, con una respuesta mínima `{"status":"ok"}` que no requiere base de datos ni expone configuración.

## Autenticación

- `POST /api/auth/login`: acepta `identifier` con correo o nombre de usuario y contraseña; también conserva compatibilidad temporal con los campos `email` o `username`. Responde con JWT Bearer de vida limitada y un perfil sin credenciales.
- `GET /api/auth/me`: devuelve el usuario autenticado y sus roles vigentes.
- `POST /api/auth/change-password`: requiere la contraseña actual y una nueva contraseña de 12 a 128 caracteres. Devuelve un token renovado; la versión de autenticación invalida las sesiones anteriores y registra el cambio sin almacenar contraseñas en auditoría.
- `GET /api/admin/users`: lista usuarios con paginación; requiere rol `admin`.
- `POST /api/admin/users`: crea un usuario y asigna uno o más roles; requiere rol `admin`. La contraseña debe tener entre 12 y 128 caracteres.
- `PATCH /api/admin/users/{user_id}/status`: activa o desactiva un usuario; requiere rol `admin`. No permite desactivar la propia cuenta ni al último administrador activo.

Enviar el token en `Authorization: Bearer <token>`. Los roles y la versión de autenticación se consultan en la base de datos en cada petición autenticada, por lo que desactivar una cuenta, cambiar sus roles o actualizar su contraseña invalida inmediatamente el acceso anterior. No existe registro público ni se aceptan credenciales en parámetros de URL.

El primer administrador se crea interactivamente con `python -m app.cli create-admin`, después de aplicar migraciones. El comando rehúsa crear administradores adicionales; las altas posteriores requieren una sesión administrativa.

## Catálogo académico y estudiantes

Las rutas académicas requieren un token de administrador o coordinador. La paginación devuelve `items`, `total`, `limit` y `offset`; el límite máximo por solicitud es 100.

- `GET/POST /api/careers`, `GET/PATCH /api/careers/{id}`: búsqueda por nombre/código, estado activo y edición/desactivación lógica.
- `GET/POST /api/competencies`, `GET/PATCH /api/competencies/{id}`: búsqueda y filtro por categoría; el catálogo conserva las competencias referenciadas al desactivarlas.
- `GET/POST /api/students`, `GET/PATCH /api/students/{id}`: búsqueda, filtros por carrera/estado y gestión de perfil/disponibilidad.
- `GET/POST /api/students/{id}/competencies`: consulta o registra una puntuación declarada con evidencia; la evaluación nueva queda siempre pendiente.
- `POST /api/students/{id}/competencies/{assessment_id}/review`: un administrador o coordinador verifica/rechaza una evaluación pendiente y registra evaluador y fecha.

El esquema de actualización de estudiante rechaza campos no permitidos, incluyendo promedio y elegibilidad. Esos datos no se pueden alterar mediante este CRUD. Una puntuación autodeclarada no se considera validada hasta una revisión con evidencia documentada.

Los catálogos de carreras y competencias son de solo lectura para el rol `company`, para que pueda definir vacantes sin acceder a expedientes de estudiantes. Las modificaciones y los registros de estudiantes siguen restringidos a personal universitario.

## Portal estudiantil

- `PATCH /api/students/{id}/portal-account`: vincula una cuenta existente usando `{"user_email":"estudiante@example.edu"}`; enviar `null` para desvincular. Solo administrador. La cuenta debe estar activa, tener rol `student` y no estar asociada a otro perfil.
- `GET /api/portal/student`: requiere rol `student` y responde únicamente con el perfil vinculado, sus competencias/evidencias, convocatorias asociadas que no estén en borrador y la propuesta de la última optimización persistida por convocatoria. También expone el historial y la etapa de decisión de cada propuesta.
- `PATCH /api/portal/student/profile`: permite editar solo nombres, correo de contacto, resumen profesional, disponibilidad y modalidad preferida. No acepta carrera, semestre, estado, créditos, promedio ni elegibilidad.
- `GET /api/portal/competencies`: devuelve el catálogo activo disponible para la cuenta estudiantil.
- `POST /api/portal/student/competencies`: envía una competencia y evidencia declaradas por el estudiante; se guardan como `pending` con origen `student_self_report`.
- `PATCH /api/portal/student/competencies/{assessment_id}`: permite actualizar una declaración propia que aún esté pendiente y añade evidencia nueva sin borrar el historial. Una competencia verificada o rechazada requiere revisión institucional y no se puede alterar desde el portal.

Si la cuenta aún no se vinculó a un perfil, el portal responde `409`. No se exponen datos de otros estudiantes. La propuesta más reciente puede responderse según el flujo y los permisos descritos a continuación.

## Decisiones de asignación

- `POST /api/optimization-assignments/{assignment_id}/decision`: agrega una decisión al historial de la propuesta vigente. El estudiante asignado responde primero con `accepted` o `rejected`; solo tras su aceptación una cuenta asociada a la empresa de esa vacante puede responder; después de ambas aceptaciones, administrador o coordinador puede registrar `institutionally_confirmed`, `observed` o `denied`. Las respuestas `observed` y `denied` exigen justificación.
- Las decisiones solo se aceptan para la ejecución de optimización más reciente de la convocatoria. Una propuesta histórica, rechazada o confirmada no admite nuevas decisiones.
- `GET /api/portal/company/assignments`: requiere rol `company`; devuelve propuestas de sus empresas que el estudiante ya aceptó, paginadas. Incluye nombre/código/carrera y el historial de decisión, pero no correo ni expediente académico.
- `GET /api/rejection-incidents`: requiere rol `admin` o `coordinator` y devuelve los rechazos estudiantiles o empresariales pendientes de revisión.
- `POST /api/calls/{call_id}/reoptimization-authorizations`: requiere rol `admin` o `coordinator`. Autoriza o deniega una reoptimización mediante `authorized`, `justification`, ejecución original, ejecuciones de matching y parámetros; no ejecuta el modelo cuando se deniega.
- `GET /api/notifications` y `POST /api/notifications/{notification_id}/read`: consulta y marca notificaciones internas del usuario autenticado.

Un rechazo queda auditado y no dispara otra optimización. Si el personal universitario decide reoptimizar manualmente la convocatoria, el solver excluye la pareja estudiante-vacante rechazada y persiste el conteo de parejas excluidas. La confirmación institucional solo se permite después de las dos aceptaciones; después de confirmar una asignación, la convocatoria ya no admite otra optimización que pudiera sustituirla.

## Empresas y vacantes

Las rutas de empresas y vacantes requieren un token con rol `admin`, `coordinator` o `company`. El personal universitario puede consultar y gestionar empresas; un usuario con rol de empresa solo ve empresas a las que está asociado en `company_users`, y las empresas ajenas responden como no encontradas para evitar revelar su existencia.

- `GET /api/companies`: lista paginada, con búsqueda, filtro por sector y `active_only`.
- `GET/PATCH /api/companies/{id}`: consulta o actualiza los datos de una empresa dentro del ámbito autorizado. Solo personal universitario puede cambiar `is_active`.
- `POST /api/companies`: crea una empresa; solo administrador o coordinador.
- `POST /api/companies/{id}/users`, `GET /api/companies/{id}/users` y `DELETE /api/companies/{id}/users/{user_id}`: el administrador asocia/desasocia cuentas que tengan rol `company` y consulta sus vínculos.
- `GET/POST /api/vacancies`, `GET/PATCH /api/vacancies/{id}`: consulta, crea y actualiza vacantes con carreras, ponderaciones, competencias y requisitos.

El personal especifica `company_id` al crear una vacante. Una cuenta de empresa puede omitirlo si pertenece a una sola empresa asociada; si pertenece a varias, debe elegir una de ellas. La autorización se comprueba en el servidor en cada operación.

Una vacante nueva siempre se crea como `draft`. Para pasarla a `open`, debe aceptar al menos una carrera y definir competencias cuya suma de `weight_percent` sea exactamente 100. Al menos una competencia debe ser obligatoria o pertenecer a un grupo alternativo. Los pesos admiten hasta cuatro decimales porcentuales, precisión compatible con su almacenamiento como fracción de seis decimales. Un grupo alternativo requiere al menos dos opciones y sus miembros deben marcarse obligatorios; el grupo representa una condición de “cualquiera una”. Los requisitos textuales opcionales también admiten grupos alternativos bajo la misma regla. La validación ocurre en el servicio antes de guardar cada cambio.

## Reclutamiento bidireccional

Las empresas pueden reclutar desde oportunidades publicadas sin crear una convocatoria institucional. Los estudiantes pueden explorar esas oportunidades, consultar una compatibilidad explicable, postular y responder invitaciones.

- `GET /api/recruitment/opportunities`: requiere `student`; devuelve oportunidades abiertas, fecha de publicación, compatibilidad, competencias coincidentes/faltantes y plazas disponibles.
- `GET /api/recruitment/vacancies/{vacancy_id}/students`: requiere `company` asociado a la empresa de la vacante o `admin`; ordena candidatos por elegibilidad y compatibilidad.
- `POST /api/recruitment/vacancies/{vacancy_id}/applications`, `GET /api/recruitment/applications`: estudiante crea y consulta sus postulaciones; empresa consulta postulaciones de sus empresas; administrador puede supervisarlas.
- `POST /api/recruitment/applications/{id}/decision`: la empresa acepta o rechaza. Una aceptación no confirma la asignación: crea una vinculación pendiente que el estudiante debe aceptar mediante `POST /api/recruitment/linkages/{id}/decision`.
- `POST /api/recruitment/applications/{id}/withdraw`: permite al estudiante retirar una postulación no formalizada.
- `POST /api/recruitment/vacancies/{vacancy_id}/invitations`, `GET /api/recruitment/invitations`: la empresa envía invitaciones y consulta las suyas; el estudiante consulta las recibidas.
- `POST /api/recruitment/invitations/{id}/decision`: el estudiante acepta o rechaza. Si acepta, la empresa debe completar la confirmación con `POST /api/recruitment/invitations/{id}/confirm`.
- `POST /api/recruitment/invitations/{id}/cancel`: la empresa puede cancelar mientras no haya vinculación confirmada.
- `GET /api/recruitment/linkages`: lista vinculaciones según el rol y ámbito del usuario.
- `GET/POST /api/recruitment/chat/{vacancy_id}/{student_id}`: el estudiante asociado y los usuarios de la empresa de esa vacante pueden leer y enviar mensajes si existe una postulación o invitación. Solo se puede enviar mientras alguno de esos procesos siga activo; el historial queda disponible para las partes después del cierre. Administración no tiene acceso al chat.

Las decisiones y transiciones se guardan en `recruitment_state_history`; los avisos se registran en las notificaciones internas del usuario. La confirmación bloquea la fila de la oportunidad y comprueba las plazas reservadas dentro de la transacción. Invitaciones pendientes y vinculaciones pendientes/confirmadas reservan cupos; una oportunidad llena no acepta postulaciones ni nuevas invitaciones. Los registros terminales pueden conservarse y el par estudiante-oportunidad puede iniciar un nuevo proceso; no se permite duplicar procesos activos ni vinculaciones.

La puntuación de competencias es calculada por una única función compartida por el portal de oportunidades y el matching institucional. La elegibilidad/revisión manual conserva las reglas académicas existentes. El puntaje y la optimización son recomendaciones: no aceptan ni rechazan candidatos automáticamente. La confirmación registra una vinculación académica/práctica, no un contrato laboral.

La migración `f83d9a1c6b42` elimina las restricciones únicas históricas por par de postulaciones e invitaciones para permitir nuevos procesos tras estados terminales. No elimina ni modifica filas existentes; los índices por estudiante/vacante/estado y la validación transaccional del servicio se mantienen. La restricción única de vinculaciones por par se conserva. El downgrade vuelve a crear las restricciones anteriores y puede fallar si ya existen varios registros históricos para el mismo par; antes de revertir, respalde y reconcilie esos datos.

La migración `e4b7f2a9c613` añade el resumen profesional del estudiante y la fecha de publicación de oportunidades. Es aditiva; rellena `published_at` de oportunidades abiertas existentes con su `updated_at` y no elimina perfiles ni vacantes.

La migración `b6c71a9e3d42` añade mensajes privados asociados a una vacante y un estudiante; las partes se autorizan según la empresa y las postulaciones/invitaciones existentes.

## Convocatorias

Las rutas de convocatorias requieren rol `admin` o `coordinator`; las empresas y estudiantes no pueden consultar ni alterar cohortes institucionales.

- `GET /api/calls`: lista paginada, con búsqueda por nombre/período y filtro `status`.
- `GET /api/calls/{id}`: consulta una convocatoria con los participantes y vacantes asociados.
- `POST /api/calls`: crea una convocatoria en estado `draft`; opcionalmente recibe `student_ids` y `vacancy_ids`.
- `PATCH /api/calls/{id}`: edita una convocatoria en borrador, publica con `{"status":"open"}` o cancela con `{"status":"cancelled"}`.

La fecha de cierre debe ser igual o posterior a la de inicio. Los participantes estudiantes deben estar activos y pertenecer a carreras activas; las vacantes deben estar publicadas y pertenecer a empresas activas. Estos filtros validan la inclusión en la convocatoria, pero no afirman que cada estudiante cumpla los requisitos de cada vacante: esa compatibilidad se determina por el proceso de matching. La publicación exige al menos un estudiante y una vacante. Una convocatoria publicada no se puede editar, y los estados de evaluación/optimización/resultados se reservarán para los servicios que ejecuten esas etapas; no se pueden establecer manualmente desde este CRUD.

## Matching y compatibilidad

Las rutas de matching requieren rol `admin` o `coordinator`.

- `POST /api/calls/{call_id}/matching`: calcula compatibilidad para una vacante que pertenezca a una convocatoria abierta o en evaluación. Recibe `{"vacancy_id": 123}` y devuelve candidatos, puntajes, estado de elegibilidad y razones explicables.
- `GET /api/calls/{call_id}/matching-runs`: devuelve el historial paginado de cálculos guardados.
- `GET /api/matching-runs/{run_id}`: recupera la instantánea completa de una ejecución anterior, aunque después cambien los perfiles.

La versión `deterministic_compatibility_v1` no es un modelo de IA: calcula una suma ponderada de puntuaciones de competencias verificadas, con pesos que totalizan 100 %. Para un grupo de competencias alternativas, el puntaje del grupo es el promedio ponderado de las opciones verificadas multiplicado por el peso conjunto del grupo; basta con una opción verificada que alcance su mínimo. Una evaluación pendiente o ausente no aporta puntos.

Los requisitos de carrera, semestre, promedio y competencias obligatorias determinan compatibilidad verificable. Un incumplimiento comprobado marca `ineligible`; falta de datos o condiciones que el perfil no puede evaluar automáticamente marcan `review_required`; solo los pares que superan los controles verificables sin revisión pendiente se marcan `eligible`. Requisitos textuales, experiencia sin datos estructurados, promedio ausente cuando es requerido y horario libre no comparable requieren revisión manual. La disponibilidad horaria y la preferencia de modalidad no se incorporan al puntaje porque las vacantes actuales no almacenan una demanda horaria estructurada ni una política de modalidad comparable.

Cada cálculo se guarda en `matching_runs` como instantánea inmutable con algoritmo, fecha, conteos y explicaciones; los resultados se recalculan solo al solicitar una nueva ejecución. El endpoint analiza una vacante a la vez y no decide asignaciones ni optimiza la cobertura.

## Optimización de asignaciones

Las rutas de optimización requieren rol `admin` o `coordinator`.

- `POST /api/calls/{call_id}/optimization-runs`: crea una ejecución de optimización.
- `GET /api/calls/{call_id}/optimization-runs`: devuelve el historial paginado de ejecuciones.
- `GET /api/optimization-runs/{run_id}`: recupera parámetros, resumen y asignaciones de una ejecución.
- `POST /api/calls/{call_id}/pareto-frontiers`: calcula y persiste el análisis de frontera de Pareto a partir de las ejecuciones de matching seleccionadas.
- `GET /api/calls/{call_id}/pareto-frontiers`: lista análisis de Pareto guardados; `GET /api/pareto-frontier-analyses/{analysis_id}` recupera sus puntos.
- `POST /api/calls/{call_id}/sensitivity-analyses`: recorre valores del peso de cobertura para medir la respuesta de los objetivos y persiste cada punto.
- `GET /api/calls/{call_id}/sensitivity-analyses`: lista los análisis guardados; `GET /api/optimization-sensitivity-analyses/{analysis_id}` recupera sus muestras.
- `POST /api/calls/{call_id}/scenario-comparisons`: compara de 2 a 10 escenarios nombrados con pesos de cobertura/compatibilidad definidos por el usuario.
- `GET /api/calls/{call_id}/scenario-comparisons`: lista comparaciones guardadas; `GET /api/scenario-comparisons/{comparison_id}` devuelve resultados, estados y asignaciones de cada escenario.

La solicitud requiere `matching_run_ids`, una ejecución de matching guardada para cada vacante actualmente publicada y activa de la convocatoria. Acepta `method` (`lexicographic` o `weighted_sum`), `coverage_weight`, `compatibility_weight` y `time_limit_seconds` (1–120, predeterminado 30). La suma ponderada requiere pesos entre 0 y 1 que sumen exactamente 1. La estrategia lexicográfica maximiza primero cobertura y, si obtiene la cobertura óptima, maximiza la suma de puntajes de compatibilidad. La suma ponderada combina cobertura normalizada por el máximo teórico de asignaciones y compatibilidad normalizada por 100 puntos.

El modelo de programación lineal entera binaria se ejecuta en Pyomo con `appsi_highs`. Cada estudiante puede recibir como máximo una vacante y cada vacante respeta su capacidad. Solo se consideran pares `eligible` de las instantáneas de matching seleccionadas; pares con revisión manual o no elegibles se excluyen. La ejecución síncrona está limitada a 50.000 pares elegibles. La ausencia de pares elegibles produce una solución vacía óptima sin invocar el solver.

El estado de cada resultado distingue `optimal`, `feasible`, `time_limit`, `infeasible`, `unresolved` y `solver_error`; una solución factible o limitada por tiempo no debe interpretarse como óptima. Las ejecuciones, parámetros, asignaciones y auditoría se guardan para reproducibilidad. Solo resultados óptimos o factibles pasan la convocatoria a `preliminary_results` (también si el límite de tiempo termina con una solución). La asignación guardada es preliminar; las respuestas se registran por separado mediante el flujo de decisiones.

El análisis de Pareto resuelve compatibilidad máxima por nivel entero de cobertura, elimina puntos dominados y persiste el resultado sin convertirlo en asignaciones operativas. Usa un límite global de 1–120 segundos y como máximo 500 niveles; un análisis que no certifique todos los niveles se devuelve como `incomplete`, sin presentar puntos no probados como frontera completa. Las parejas rechazadas también se excluyen y una asignación institucionalmente confirmada bloquea análisis posteriores.

El análisis de sensibilidad solicita entre 2 y 21 puntos y un límite de tiempo igual o mayor a esa cantidad. Barre pesos equiespaciados `coverage_weight` entre 0 y 1, con `compatibility_weight = 1 - coverage_weight`; cada muestra conserva el estado del solver y métricas de los resultados. El estado global es `complete` solo si todas las muestras alcanzan optimalidad. Es un análisis empírico discreto de pesos, no un cálculo de precios sombra, y no crea asignaciones operativas.

La comparación de escenarios requiere `matching_run_ids`, `scenarios` (2–10 entradas con `name`, `coverage_weight` y `compatibility_weight`) y `time_limit_seconds`. Cada par de pesos debe sumar exactamente 1 y los nombres no pueden repetirse. Los escenarios conservan iguales las instantáneas de matching, capacidades, participantes y exclusiones; solo cambian los pesos del objetivo. El presupuesto total debe permitir al menos un segundo por escenario. La respuesta identifica resultados no óptimos y conserva asignaciones identificables para comparación, sin crear ni reemplazar propuestas operativas. Solo se marca completa cuando todos los escenarios son óptimos.

## Analítica y reportes

`GET /api/analytics/calls/{call_id}` requiere rol `admin` o `coordinator` y consolida datos reales de la convocatoria solicitada. Para cada vacante toma la ejecución de matching más reciente y devuelve conteos de pares evaluados/elegibles/revisión/no elegibles, bandas de compatibilidad para pares elegibles y estadísticas de la última optimización, incluidas sus asignaciones. Los conteos de elegibilidad son pares estudiante-vacante, no estudiantes únicos. La capacidad utilizada para la métrica de utilización es la capacidad actual de las vacantes; los resultados de optimización son históricos e inmutables.

Si no hay ejecuciones de matching u optimización, las métricas correspondientes se devuelven vacías o nulas, sin generar datos de reemplazo. La ruta `/reports` del frontend descarga un CSV derivado de esta respuesta: resumen, vacantes y asignaciones de la última optimización disponible. El archivo se genera en el navegador; no se almacena en el servidor.

## Resultados históricos

La vista `/results` del frontend utiliza `GET /api/calls/{call_id}/optimization-runs` para paginar el historial (20 ejecuciones por página) y `GET /api/optimization-runs/{run_id}` para consultar las asignaciones guardadas de una ejecución. Ambas rutas requieren rol `admin` o `coordinator`. Además, el personal universitario puede confirmar una asignación con `POST /api/optimization-assignments/{assignment_id}/decision`, pero solo después de las aceptaciones del estudiante y la empresa. Consultar una propuesta no implica aceptación ni confirmación.
