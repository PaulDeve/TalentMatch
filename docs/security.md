# Seguridad de autenticación (Etapa 3)

## Credenciales y tokens

- Las contraseñas se almacenan con Argon2 mediante `pwdlib`; nunca se devuelven en las respuestas.
- La API emite JWT HS256 con expiración configurable (30 minutos por defecto), emisor fijo y validación de firma, emisor y expiración.
- El secreto se inyecta como `JWT_SECRET_KEY`; debe tener al menos 32 caracteres aleatorios. No se guarda en Git ni se escribe en logs.
- En producción la aplicación no inicia sin secreto. En desarrollo, los endpoints de autenticación responden `503` si falta, en vez de usar una clave de reserva.
- Los roles, el estado activo y la versión de autenticación se consultan en base de datos en cada petición autenticada; desactivar la cuenta o cambiar la contraseña invalida inmediatamente sus tokens anteriores.
- El frontend mantiene el token solo en memoria; cerrar sesión o recargar la página requiere autenticarse de nuevo.

## Roles y altas

Las rutas de administración requieren el rol `admin`. No hay registro público. El primer administrador se crea interactivamente con `python -m app.cli create-admin`; las contraseñas se solicitan con entrada oculta. La migración de roles debe aplicarse primero. Altas y cambios de estado de usuarios dejan un evento de auditoría sin registrar credenciales.

## Alcance actual y límites

La autenticación usa tokens Bearer, no cookies de navegador. No hay flujo de recuperación de contraseña, refresh token, revocación individual selectiva ni limitación de intentos de login en esta etapa. El cambio de contraseña invalida todas las sesiones anteriores y devuelve un token renovado para la sesión actual. Antes de exposición pública, configure TLS, almacenamiento seguro de secretos, límites de tasa y monitoreo. Los endpoints de dominio deben aplicar permisos propios; no basta con ocultar acciones en el frontend.
