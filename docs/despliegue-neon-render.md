# Despliegue gratuito con Neon y Render

Esta guía despliega el frontend como sitio estático en Render, la API como servicio web en Render y PostgreSQL en Neon. Está pensada para una demostración; los servicios gratuitos pueden suspenderse cuando están inactivos y no ofrecen disponibilidad de producción.

## Antes de empezar

Necesitas:

- Una cuenta de GitHub con el proyecto en un repositorio.
- Una cuenta de [Neon](https://neon.com/) y otra de [Render](https://render.com/).
- Python 3.11 o superior para ejecutar las migraciones y crear el primer administrador desde tu PC.
- Node.js 20 o superior si deseas compilar el frontend localmente.

El proyecto ya utiliza PostgreSQL y el frontend acepta una URL de API mediante `VITE_API_URL`. Render necesita leer el repositorio de GitHub para construir y desplegar ambos servicios.

### Protege las credenciales

- No subas `backend/.env`, contraseñas, tokens ni la URL de Neon a GitHub.
- Guarda la URL de Neon y `JWT_SECRET_KEY` en los campos de variables de entorno de Render.
- El archivo raíz `.gitignore` excluye los archivos `.env`. Antes de publicar el repositorio, verifica que GitHub no muestre ningún `.env`.
- Si ya tienes un `backend/.env` local, no lo sobrescribas: actualiza solo su línea `DATABASE_URL` y conserva los demás valores.

## 1. Crear la base de datos en Neon

1. En Neon, crea un proyecto PostgreSQL. Elige una región cercana a la región que usarás en Render.
2. En el proyecto, selecciona **Connect** y elige la rama, la base de datos y el rol que utilizará la aplicación.
3. Activa **Connection pooling** y copia la URL de conexión. El host de la conexión agrupada normalmente incluye `-pooler`.
4. Conserva la URL completa, incluidos parámetros como `sslmode=require` y `channel_binding=require`, si aparecen. La aplicación acepta el formato PostgreSQL generado por Neon.

La URL contiene usuario y contraseña. No la publiques ni la pegues en un issue, captura de pantalla o archivo versionado.

## 2. Crear el esquema en Neon y el administrador

Primero se ejecutan las migraciones contra Neon. Esto crea las tablas y roles iniciales; no importa los datos de una base MySQL anterior.

1. Abre `backend/.env`. Si no existe, créalo copiando `backend/.env.example`.
2. Cambia `DATABASE_URL` por la URL copiada de Neon, sin modificarla. Mantén `APP_ENV=development` para esta tarea local o asegúrate de que `JWT_SECRET_KEY` exista y tenga al menos 32 caracteres.
3. Abre PowerShell y ejecuta:

   ```powershell
   Set-Location C:\xampp\htdocs\TelentMatch\backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m alembic upgrade head
   python -m app.cli create-admin
   ```

   Si ya tienes el entorno virtual y las dependencias instaladas, puedes omitir los tres primeros comandos.

4. `create-admin` pedirá correo, nombre y contraseña. La contraseña debe tener al menos 12 caracteres. Este usuario quedará guardado en Neon.

Si el comando de migración termina correctamente, el esquema está preparado. No ejecutes una importación de datos MySQL sobre este proceso: es una tarea separada.

## 3. Desplegar la API en Render

1. En Render, selecciona **New > Web Service** y conecta el repositorio de GitHub.
2. Configura el servicio:

   | Campo | Valor |
   | --- | --- |
   | Root Directory | `backend` |
   | Runtime | `Python` |
   | Build Command | `pip install -r requirements.txt` |
   | Start Command | `python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT` |

   Selecciona una región cercana a Neon. Render asignará una URL pública al servicio, por ejemplo `https://matching-api.onrender.com`.

3. En **Environment**, añade estas variables:

   | Nombre | Valor |
   | --- | --- |
   | `APP_ENV` | `production` |
   | `DATABASE_URL` | La URL completa de Neon copiada en el paso 1 |
   | `JWT_SECRET_KEY` | Un secreto nuevo generado con el comando siguiente |
   | `CORS_ORIGINS` | Se completará con la URL del frontend en el paso 4 |

   Genera el secreto desde PowerShell:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   Copia el resultado directamente al campo `JWT_SECRET_KEY` de Render. No lo compartas ni lo reutilices en otros proyectos.

4. Guarda los cambios y despliega. El comando de inicio aplica las migraciones antes de iniciar la API. Si no existen cambios de esquema, Alembic no vuelve a crear las tablas.
5. Comprueba el endpoint de salud en el navegador:

   ```text
   https://<url-del-backend>.onrender.com/api/health
   ```

   Sustituye `<url-del-backend>` por el nombre real del servicio.

## 4. Desplegar el frontend en Render

1. En Render, selecciona **New > Static Site** y conecta el mismo repositorio y rama.
2. Configura:

   | Campo | Valor |
   | --- | --- |
   | Root Directory | `frontend` |
   | Build Command | `npm ci && npm run build` |
   | Publish Directory | `dist` |

3. En las variables de entorno de compilación, agrega:

   | Nombre | Valor |
   | --- | --- |
   | `VITE_API_URL` | `https://<url-del-backend>.onrender.com/api` |

   Usa la URL del servicio de API que creaste en el paso anterior. No agregues una barra al final. Esta variable se incorpora durante la compilación, así que si la cambias luego debes volver a desplegar el sitio.

4. Despliega el sitio y copia la URL pública que Render le asigne, por ejemplo `https://matching-web.onrender.com`.

### Habilitar las rutas de React

En la configuración del Static Site, agrega una regla de rewrite para que las rutas de React Router funcionen también al recargar la página:

| Source | Destination | Action |
| --- | --- | --- |
| `/*` | `/index.html` | Rewrite |

## 5. Permitir el frontend en CORS

La API solo acepta orígenes permitidos. Vuelve al servicio de API en Render y actualiza `CORS_ORIGINS` con el origen exacto del Static Site:

```text
["https://<url-del-frontend>.onrender.com"]
```

No agregues `/` al final ni `/api`. Guarda el cambio y deja que Render vuelva a desplegar la API.

## 6. Verificar el despliegue

1. Abre la URL del frontend.
2. Inicia sesión con la cuenta de administrador creada en el paso 2.
3. Prueba una consulta que use la API, por ejemplo abrir el Dashboard.
4. Recarga una ruta interna del frontend. Debe cargar de nuevo gracias a la regla de rewrite.
5. Si algo falla, revisa los **Logs** del servicio correspondiente en Render:
   - Logs de API para errores de conexión a Neon, migraciones o inicio de Uvicorn.
   - Logs del Static Site para errores de `npm ci` o `npm run build`.
   - La consola del navegador para errores de CORS o URL de API.

## Solución de problemas

### Error de conexión a Neon

- Comprueba que `DATABASE_URL` sea la URL completa copiada desde **Connect**.
- No elimines sus parámetros SSL.
- Usa la conexión pooled de Neon para el servicio web.
- Si cambiaste o rotaste la contraseña del rol en Neon, actualiza `DATABASE_URL` en Render.

### Error de CORS en el navegador

- `CORS_ORIGINS` debe contener el dominio exacto del frontend en formato de arreglo JSON.
- `VITE_API_URL` debe apuntar al dominio de la API y terminar en `/api`.
- Después de cambiar cualquiera de esas variables, vuelve a desplegar el servicio correspondiente.

### Error 502 o API sin iniciar

- Revisa los logs de Render y confirma que el comando de inicio incluya `--host 0.0.0.0 --port $PORT`.
- Confirma que `APP_ENV=production` y que `JWT_SECRET_KEY` tenga al menos 32 caracteres.
- Si la migración falla, revisa primero la conexión a Neon y los mensajes de Alembic.

### Render tarda en responder

En el plan gratuito, el servicio web puede suspenderse tras un período sin solicitudes. La primera petición posterior puede tardar mientras Render lo inicia. Neon también puede suspender su cómputo cuando está inactivo.

## Migrar datos existentes desde MySQL

El cambio de SQLAlchemy y las migraciones de Alembic preparan PostgreSQL, pero **no copian registros desde MySQL**. Si la base MySQL anterior contiene información que debes conservar:

1. Conserva una copia de seguridad de MySQL y no elimines su volumen.
2. Haz una exportación de los datos y planifica su conversión e importación a Neon.
3. Verifica conteos, relaciones, restricciones y datos de usuarios antes de poner la nueva base en uso.
4. Cambia el servicio a Neon solo cuando la importación esté comprobada.

La base nueva puede desplegarse vacía para una demostración; para datos que deban conservarse, la importación debe realizarse por separado y probarse antes del cambio definitivo.
