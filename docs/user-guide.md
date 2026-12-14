# Guía operativa

## Preparación

1. Configure PostgreSQL mediante `DATABASE_URL` y defina `JWT_SECRET_KEY` de al menos 32 caracteres aleatorios.
2. Ejecute `python -m alembic upgrade head` desde `backend`.
3. En una instalación sin administrador, ejecute `python -m app.cli create-admin`; introduzca el correo, nombre y contraseña cuando se pidan. La contraseña debe tener al menos 12 caracteres.
4. Inicie la API y el frontend según el README e inicie sesión en `/login`.
5. El administrador puede crear usuarios de tipo administrador, coordinador, empresa o estudiante desde `/admin/users`. No existe registro público.

## Cuenta y seguridad

En **Configuración**, cada usuario consulta su correo y roles y puede cambiar la contraseña verificando primero la contraseña actual. La nueva contraseña debe tener entre 12 y 128 caracteres; al actualizarla se invalidan las sesiones anteriores y esta sesión continúa con un token renovado.

## Dashboard

La página de inicio consulta indicadores reales según el rol: el personal universitario ve conteos institucionales; la empresa, únicamente sus empresas y vacantes autorizadas; y el estudiante, competencias, convocatorias y propuestas de su propio portal. Si un endpoint no está disponible, el indicador muestra el error en lugar de sustituirlo por datos simulados.

## Catálogos y perfiles

- Registre primero las carreras y competencias; códigos y nombres son únicos. Desactivar un elemento lo conserva para el historial.
- Desde Estudiantes, cree un perfil con código anónimo, carrera y semestre. Los datos personales son opcionales.
- Seleccione un estudiante para consultar o registrar competencias. Cada evaluación debe adjuntar tipo y descripción de evidencia; se guarda como pendiente.
- Revise la evidencia para verificar o rechazar la evaluación. Una competencia ya resuelta no se puede alterar con el flujo de revisión inicial.
- Promedio académico y elegibilidad no forman parte del formulario de edición; no introduzca valores de notas no validados.

Todas estas operaciones del módulo académico están restringidas a administradores y coordinadores tanto en API como en la interfaz. La documentación interactiva de la API está disponible en `/docs`.

### Importar el registro de estudiantes

Desde `backend`, el script `import_student_batch.py` valida e importa las hojas `cuentas`, `perfiles` y `competencias` de un Excel. Primero puede validarlo sin escribir datos:

```powershell
python import_student_batch.py --file ..\Registro_50_estudiantes_UNA_Puno.xlsx --dry-run
```

La importación activa únicamente los perfiles con estado `Regular`. Convierte promedios de la escala 0–20 a 0–100 y normaliza la modalidad a `onsite`, `hybrid` o `remote`. Para competencias, asigna 60 a `Básico` y 80 a `Intermedio`, conservando el estado de revisión indicado en la hoja. Estas puntuaciones son equivalencias operativas, no calificaciones oficiales. En el portal estudiantil pueden aportar a un porcentaje provisional mientras estén pendientes; no aparecen como competencias verificadas ni sustituyen la revisión de evidencias. El matching institucional solo puntúa competencias verificadas con evidencia.

Para importar, la base PostgreSQL debe estar configurada y migrada. Genere contraseñas aleatorias distintas y guárdelas fuera del repositorio:

```powershell
python import_student_batch.py --file ..\Registro_50_estudiantes_UNA_Puno.xlsx --credentials-out C:\Users\TU_USUARIO\Documents\credenciales_estudiantes.csv
```

El archivo de credenciales contiene contraseñas iniciales en texto plano; compártalo de forma segura y elimínelo cuando ya no sea necesario. El script no sobrescribe cuentas, perfiles ni archivos de credenciales existentes.

Para importar el archivo de empresas, primero deben existir los perfiles y cuentas estudiantiles. El importador crea las cuentas empresariales con contraseñas nuevas, registra las vacantes como abiertas y abre la convocatoria en la fecha actual; conserva el cierre indicado en el Excel. Convierte el promedio mínimo de 13.5 en escala 0–20 a 67.5 en escala 0–100. Los sitios web se guardan en la descripción de la empresa y las duraciones en meses se convierten a semanas de cuatro semanas por mes.

```powershell
python import_company_batch.py --file ..\TalentMatch_10_empresas_Puno.xlsx --students-file ..\Registro_50_estudiantes_UNA_Puno.xlsx --dry-run
python import_company_batch.py --file ..\TalentMatch_10_empresas_Puno.xlsx --students-file ..\Registro_50_estudiantes_UNA_Puno.xlsx --credentials-out C:\Users\TU_USUARIO\Documents\credenciales_empresas.csv
```

Valide antes sin cambiar la base con `--dry-run`. La convocatoria incluye los perfiles `Regular` del registro de estudiantes y exige que cada uno tenga su cuenta de portal vinculada.

## Portal estudiantil

- El administrador crea una cuenta con rol estudiante en Administración de usuarios y, desde el perfil académico correspondiente, vincula el correo de esa cuenta. No hay registro público; la cuenta debe estar activa y no puede estar asociada a otro perfil.
- En **Mi perfil**, el estudiante actualiza nombres, correo de contacto, resumen profesional, disponibilidad y modalidad. Carrera, semestre, créditos, promedio, estado académico y elegibilidad permanecen bajo control universitario.
- En **Mis competencias**, el estudiante declara competencias, nivel y evidencia, y puede corregir una declaración mientras siga pendiente. La nueva evidencia queda pendiente de revisión; el estudiante no puede validar ni modificar competencias ya revisadas.
- El estudiante inicia sesión con esa cuenta y consulta `/my-portal`: sus propios datos académicos, competencias/evidencias, convocatorias no borrador y la propuesta de la última optimización guardada. Solo el estudiante vinculado puede aceptar o rechazar su propuesta.
- Tras la aceptación del estudiante, una cuenta de empresa asociada a la vacante puede responder en `/company/assignments`. La empresa solo ve propuestas aceptadas por el estudiante y los datos mínimos para identificar al candidato: nombre, código, carrera, vacante y compatibilidad.
- Cuando ambas partes aceptan, un administrador o coordinador puede confirmar institucionalmente desde `/results`. La confirmación no se permite antes y no equivale a completar la práctica.
- Un rechazo se registra con su autor, fecha y comentario opcional; no inicia otra optimización. La universidad decide manualmente si vuelve a ejecutar el matching y la optimización. En una nueva optimización de la misma convocatoria, la pareja estudiante-vacante rechazada se excluye; el estudiante aún puede ser considerado para otras vacantes. Una vez confirmada institucionalmente cualquier asignación, ya no se permite otra optimización para esa convocatoria.
- Las propuestas siguen siendo preliminares hasta la confirmación institucional. Ningún participante puede decidir sobre una ejecución histórica una vez que otra optimización la reemplaza.

## Reclutamiento directo empresa-estudiante

- El administrador asocia una cuenta con rol de empresa a una empresa registrada. La empresa crea y publica oportunidades desde **Vacantes**; la publicación conserva la validación de carreras y competencias del catálogo.
- Desde **Candidatos recomendados**, el personal de la empresa selecciona una oportunidad, consulta perfiles resumidos, puntajes y motivos, y puede invitar candidatos. El acceso a perfiles queda limitado a oportunidades de sus empresas.
- El estudiante consulta **Explorar oportunidades**, verifica requisitos, competencias y plazas, y filtra por búsqueda, empresa, carrera, modalidad, compatibilidad mínima y fecha de publicación. Puede tener postulaciones simultáneas en distintas oportunidades; no se admite una postulación activa duplicada al mismo puesto.
- La empresa acepta o rechaza cada postulación. Una aceptación crea una vinculación pendiente; el estudiante la confirma o rechaza desde **Mis asignaciones**. Solo la doble aceptación confirma la asignación.
- Si la empresa envía una invitación, el estudiante la acepta o rechaza desde **Mis invitaciones**. Tras la aceptación, la empresa confirma desde **Invitaciones enviadas**. La empresa puede cancelar antes de la confirmación.
- Invitaciones pendientes y vinculaciones pendientes/confirmadas reservan cupos para evitar sobreasignaciones. Retirar o cancelar un proceso pendiente libera su reserva. El sistema envía notificaciones internas y conserva los cambios de estado.
- El administrador puede consultar postulaciones, invitaciones y vinculaciones; no necesita aprobar cada decisión. Las vacantes llenas no admiten nuevas postulaciones ni invitaciones. Los registros terminales se conservan y permiten iniciar un proceso nuevo con el mismo par.
- Las recomendaciones y el porcentaje de compatibilidad sirven como apoyo, no como decisión automática. La asignación refleja una vinculación gestionada por las partes y no sustituye un contrato laboral.

## Convocatorias, matching y optimización

- Configure empresas y vacantes, defina carreras/competencias requeridas y publique vacantes después de validar sus requisitos y ponderaciones.
- Cree una convocatoria con estudiantes activos y vacantes publicadas; publíquela para habilitar el cálculo de compatibilidad.
- En `/matching`, ejecute el análisis guardado para cada vacante. Revise las explicaciones y los casos pendientes de revisión manual antes de optimizar.
- En `/optimization`, seleccione una convocatoria y una ejecución guardada de matching por cada vacante disponible. Elija cobertura lexicográfica o suma ponderada, configure el límite del solver y ejecute el modelo.
- En el mismo módulo, puede calcular la frontera de Pareto para comparar cobertura y compatibilidad. Revise si el análisis quedó completo; los puntos exploratorios no crean asignaciones y no sustituyen una optimización operativa.
- Puede ejecutar un análisis de sensibilidad que recorre pesos de cobertura y compatibilidad; ajuste el número de puntos y reserve al menos un segundo por punto. Las muestras incompletas o no óptimas se identifican y no deben interpretarse como resultados óptimos.
- Configure de 2 a 10 escenarios con nombres únicos y pesos de cobertura/compatibilidad que sumen 1, y pulse **Comparar escenarios**. Las instantáneas de matching, capacidades y participantes se mantienen fijas; revise los estados y las asignaciones de cada escenario. Una comparación parcial no presenta resultados sin resolver como óptimos y no crea ni reemplaza propuestas.
- Consulte las asignaciones propuestas y el estado del solver. `optimal` indica óptimo; `feasible` y `time_limit` no garantizan optimalidad. Los resultados son preliminares y no sustituyen revisiones institucionales ni aceptación de las partes.

La optimización requiere los resultados de matching guardados y solo considera pares marcados como elegibles. La capacidad de cada vacante y una asignación máxima por estudiante se respetan en el modelo. Los datos y ejecuciones reales quedan persistidos; no se generan resultados de demostración.

- En `/analytics`, seleccione una convocatoria para visualizar los conteos de las ejecuciones de matching más recientes por vacante y las métricas de la última optimización. Las tasas usan pares estudiante-vacante; la utilización de capacidad usa la capacidad actual del catálogo.
- En `/reports`, seleccione la convocatoria y descargue un CSV con resumen, conteos por vacante y asignaciones propuestas si existe una optimización guardada. El archivo se genera en el navegador y no se conserva en el servidor.
- En `/results`, seleccione la convocatoria para revisar el historial paginado de optimizaciones y abrir el detalle de las asignaciones guardadas en cada ejecución.

Analítica y exportaciones están restringidas a administradores y coordinadores. No se incluyen métricas sintéticas cuando faltan ejecuciones.

La sección de resultados es de consulta: las propuestas y el estado del solver no representan aceptación del estudiante o de la empresa ni sustituyen la confirmación institucional.
