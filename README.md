# finanzapp-api

API REST de FinanzApp (FastAPI + PostgreSQL). Gestiona movimientos, categorías y presupuestos.

- Servicio interno: solo la WebApp lo consume por la red de Docker (no se publica el puerto 8000).
- Cada petición requiere los encabezados `X-API-Key` (autentica a la WebApp) y `X-Usuario-Id` (usuario de la sesión).
- Antes de consultar, editar o eliminar, la API verifica que el registro pertenezca a ese usuario (si no, responde 404).

| Método | Ruta | Caso de uso |
|---|---|---|
| GET | /categorias | CU-03 |
| POST | /movimientos | CU-03 |
| GET | /movimientos?mes=&categoria_id= | CU-04 |
| GET / PUT / DELETE | /movimientos/{id} | CU-04 |
| GET | /presupuestos?mes= | CU-05 |
| POST | /presupuestos (solo crea; 409 si ya existe) | CU-05 |
| PUT | /presupuestos/{id} (actualiza el límite) | CU-05 |
| GET | /resumen?mes= | CU-06 |
| GET | /health | Healthcheck de Docker |

Documentación interactiva (Swagger): `/docs`. Se despliega desde el repositorio `finanzapp-deploy`.
