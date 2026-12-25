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

## Tests

```bash
python -m pytest
```

Levantan un PostgreSQL temporal y lo borran al terminar. Usan los binarios
instalados; si no los encuentran, indicar la carpeta en `PG_BIN`.
