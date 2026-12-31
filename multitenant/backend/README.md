# Backend multi-tenant

Copia adaptada de `backend/`: varias empresas (tenants) en una instalación, sin
que ninguna vea datos de otra. El diseño general está en `../DISENO.md`.

## Puesta en marcha

Requiere **PostgreSQL 15 o superior**. SQLite no está soportado.

1. Como `postgres`, crear el usuario y la base:

   ```sql
   CREATE ROLE ipcontroller_app LOGIN PASSWORD '...';
   CREATE DATABASE ipcontroller_mt OWNER ipcontroller_app;
   ```

   La aplicación **no puede usar el usuario `postgres`** ni otro superusuario:
   ignoran el aislamiento entre empresas. Si se configura uno, no arranca.

2. Copiar `config.yaml.example` a `config.yaml` y completar la contraseña y las
   dos claves de `security`.

3. Desde esta carpeta:

   ```bash
   pip install -r requirements.txt -c constraints.txt
   alembic upgrade head
   python create_admin.py      # primera empresa y su administrador
   uvicorn app.main:app --port 8006
   ```

El usuario de `create_admin.py` también administra la plataforma: desde la
página **Empresas** crea otras y suma usuarios existentes a varias.

No hay migración desde una base de la versión de una sola empresa.

## Colectores

Hacen los pings desde cada planta (ver `../collector/README.md`) y se dan de alta
en la página **Colectores**. Exigen HTTPS:

```bash
python generate_cert.py     # ssl/server.key y ssl/server.crt
uvicorn app.main:app --host 0.0.0.0 --port 8006 \
  --ssl-keyfile ssl/server.key --ssl-certfile ssl/server.crt
```

Completar también `ssl_keyfile` y `ssl_certfile` en `config.yaml`: de ahí sale la
huella que va en el código de alta. **Conservar `server.key`**: los colectores
reconocen al servidor por esa clave. Renovar el certificado con la misma clave
no los afecta; con otra, hay que darlos de alta de nuevo. Las conexiones van a
`/collector/ws`, en el mismo puerto; usar un solo proceso de uvicorn.

- Una ubicación con colector dado de alta deja de medirse desde el servidor,
  aunque el colector esté desconectado. Las demás las mide el servidor, salvo
  con `collectors.server_ping: false`.
- Con varios en una ubicación, a cada equipo lo mide uno solo; el orden está en
  `app/core/coverage.py`. Si no lo mide nadie, su estado es `unknown`.
- Uno pausado (`PUT /api/collectors/{id}/pause`) no es candidato a medir. La pausa se
  resuelve acá: recibe una lista vacía de equipos, o de autorizados si es del relay.
- El ping y el escaneo a pedido pasan por el colector (0.3 o superior). Si no se
  pudo medir es un error (409 o 503), nunca "sin respuesta".
- El escaneo de puertos TCP (`POST /api/devices/{id}/ports`, solo administradores)
  necesita un colector 0.4 o superior. El servidor nunca lo hace: el administrador
  de una empresa podría explorar la red donde está alojado.

## Cómo se aísla

- Cada tabla con datos de una empresa tiene `tenant_id` y una política de Row
  Level Security. El token dice el tenant, `app/core/tenancy.py` se lo informa a
  PostgreSQL, y la base solo muestra y deja escribir esas filas.
- Las claves foráneas incluyen `tenant_id`, porque PostgreSQL no aplica RLS al
  validarlas.
- Las credenciales de los equipos se cifran con una clave por tenant.
- Las cuentas son globales; ser administrador o estar activo vale por tenant.

**Al agregar una tabla:** `TenantMixin` en el modelo y, en la migración, RLS,
política y claves foráneas compuestas, como en `0001_initial.py`.
**Al agregar una ruta:** su cuerpo de ejemplo en `tests/test_tenant_isolation.py`.
Los tests fallan si falta alguna de las dos cosas.

## Backup

Se hace desde el servidor, no desde la aplicación, porque incluye a todas las
empresas. Con el usuario `postgres` (el de la aplicación no puede leer todo):

```bash
pg_dump -U postgres -Fc -f ipcontroller.dump ipcontroller_mt
```

Guardar también `config.yaml`, **en otro lugar**: sin su clave de cifrado no se
pueden recuperar las contraseñas de los equipos.

- Un colector puede salir a través de otro (0.6 o superior). La web autoriza a quién
  (`collector_routes`, sin círculos y hasta 4 en cadena, `app/core/routes.py`); el
  relay recibe esa lista con su configuración.
- Desde la 0.6 los mensajes del colector llegan firmados y numerados, y se verifican en
  `app/api/collector_ws.py`. Quien ingresa con firma tiene que firmar todo. Los
  colectores hasta la 0.5 siguen entrando con el protocolo anterior.
- **Actualizar primero el servidor**, después los relays y al final los demás.

## Tests

```bash
python -m pytest
```

Levantan un PostgreSQL temporal y lo borran al terminar. Usan los binarios
instalados; si no los encuentran, indicar la carpeta en `PG_BIN`.

`test_collector_e2e.py` prueba con el colector real un corte de red, el relevo del
respaldo y tres colectores en cadena. Se saltea si no se indica el ejecutable. Con
`E2E_CUT_SECONDS=600` el corte dura 10 minutos:

```bash
COLLECTOR_BIN=../collector/target/release/collector python -m pytest -s tests/test_collector_e2e.py
```
