from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from alembic.config import Config as AlembicConfig
from alembic import command as alembic_command
from typing import Optional
import os
import shutil
import yaml
import logging
from datetime import datetime
from ..core.database import get_db, Base, get_dual_write_error_state, clear_dual_write_error_state
from ..core.deps import get_current_admin_user
from ..core.config import build_database_url, get_config_path
from ..schemas.schemas import (
    DatabaseConfigUpdate, DatabaseConfigResponse, DatabaseConfigPublic, ConnectionTest,
    MigrationResult, DualWriteStatus,
)
import app.models  # noqa: F401 - registra todas las tablas en Base.metadata

logger = logging.getLogger(__name__)

router = APIRouter()

DB_TYPE_LABELS = {"sqlite": "SQLite", "postgresql": "PostgreSQL"}

# Ruta al archivo de configuración
CONFIG_PATH = str(get_config_path())  # respeta IPCONTROL_CONFIG
ALEMBIC_INI_PATH = "alembic.ini"

def load_config():
    """Cargar configuración actual desde YAML"""
    try:
        with open(CONFIG_PATH, 'r', encoding='utf-8') as file:
            return yaml.safe_load(file)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Archivo de configuración no encontrado")

def save_config(config: dict):
    """Guardar configuración a YAML"""
    backup_path = f"config_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.yaml"
    shutil.copy2(CONFIG_PATH, backup_path)
    
    with open(CONFIG_PATH, 'w', encoding='utf-8') as file:
        yaml.dump(config, file, default_flow_style=False, allow_unicode=True)

def _public_db_config(db_config: dict) -> dict:
    """Configuracion de una base sin la contrasena, para devolver al frontend."""
    public = {k: v for k, v in db_config.items() if k not in ("password", "secondary", "enabled")}
    public["has_password"] = bool(db_config.get("password"))
    return public


def _same_database(target: DatabaseConfigUpdate, stored: dict) -> bool:
    return (
        stored.get("type") == target.type
        and (stored.get("host") or "") == (target.host or "")
        and (stored.get("port") or 5432) == (target.port or 5432)
        and (stored.get("user") or "") == (target.user or "")
        and stored.get("name") == target.name
    )


def _with_stored_password(target: DatabaseConfigUpdate, config: dict) -> DatabaseConfigUpdate:
    """El GET no devuelve la contrasena, asi que el formulario la manda vacia
    cuando no se cambia. En ese caso se usa la guardada, siempre que apunte a la
    misma base (principal o secundaria): una base distinta no hereda la
    contrasena de otra."""
    if target.password:
        return target
    current = config.get("database", {}) or {}
    for stored in (current, current.get("secondary") or {}):
        if stored.get("password") and _same_database(target, stored):
            return DatabaseConfigUpdate(
                **{**target.model_dump(exclude_unset=True), "password": stored["password"]}
            )
    return target


def test_database_connection(db_type: str, host: Optional[str] = None, 
                           port: Optional[int] = None, user: Optional[str] = None,
                           password: Optional[str] = None, name: str = "") -> ConnectionTest:
    """Probar conexión a la base de datos"""
    try:
        if db_type == "sqlite":
            if not name.endswith('.db'):
                name += '.db'
            engine = create_engine(f"sqlite:///{name}")
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return ConnectionTest(
                success=True,
                message="Conexión SQLite exitosa",
                details={"database_path": name}
            )
        
        elif db_type == "postgresql":
            if not all([host, user, password, name]):
                return ConnectionTest(
                    success=False,
                    message="Faltan parámetros requeridos para PostgreSQL"
                )
            
            port = port or 5432
            connection_string = build_database_url("postgresql", host, port, user, password, name)
            engine = create_engine(connection_string)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return ConnectionTest(
                success=True,
                message="Conexión PostgreSQL exitosa",
                details={"host": host, "port": port, "database": name}
            )
        
        else:
            return ConnectionTest(
                success=False,
                message=f"Tipo de base de datos no soportado: {db_type}"
            )
            
    except Exception as e:
        return ConnectionTest(
            success=False,
            message=f"Error de conexión: {str(e)}"
        )

@router.get("/database", response_model=DatabaseConfigResponse)
def get_database_config(current_user = Depends(get_current_admin_user)):
    """Obtener configuración actual de base de datos"""
    config = load_config()
    db_config = config.get('database', {})
    
    return DatabaseConfigResponse(
        **_public_db_config(db_config),
        current_type=db_config.get('type', 'sqlite'),
        requires_restart=True  # Siempre requiere reinicio
    )

@router.post("/database/test", response_model=ConnectionTest)
def test_database_connection_endpoint(
    db_config: DatabaseConfigUpdate,
    current_user = Depends(get_current_admin_user)
):
    """Probar conexión con nueva configuración"""
    db_config = _with_stored_password(db_config, load_config())
    return test_database_connection(
        db_config.type,
        db_config.host,
        db_config.port,
        db_config.user,
        db_config.password,
        db_config.name
    )

@router.put("/database", response_model=DatabaseConfigResponse)
def update_database_config(
    db_config: DatabaseConfigUpdate,
    current_user = Depends(get_current_admin_user)
):
    """Actualizar configuración de base de datos"""
    config = load_config()
    db_config = _with_stored_password(db_config, config)

    # Primero probar la conexión
    test_result = test_database_connection(
        db_config.type,
        db_config.host,
        db_config.port,
        db_config.user,
        db_config.password,
        db_config.name
    )
    
    if not test_result.success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La prueba de conexión falló: {test_result.message}"
        )
    
    # Actualizar configuración de base de datos, conservando la secundaria
    # de la escritura dual si la hay
    secondary = (config.get('database') or {}).get('secondary')
    config['database'] = db_config.model_dump(exclude_unset=True)
    if secondary:
        config['database']['secondary'] = secondary

    # Guardar configuración
    save_config(config)

    return DatabaseConfigResponse(
        **_public_db_config(db_config.model_dump()),
        current_type=db_config.type,
        requires_restart=True
    )

@router.post("/database/backup")
def create_database_backup(
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Crear backup completo de la base de datos actual"""
    try:
        config = load_config()
        db_type = config.get('database', {}).get('type', 'sqlite')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if db_type == "sqlite":
            # El archivo real es el que usa la app (build_database_url lo
            # ubica en backend/<name>.db), no un 'ipcontroller.db' fijo en el
            # cwd: con otro nombre de base el backup -- y por lo tanto la
            # migracion, que empieza por el -- fallaba.
            db_name = config.get('database', {}).get('name', 'ipcontroller')
            source_path = build_database_url("sqlite", None, None, None, None, db_name).replace("sqlite:///", "", 1)
            backup_path = f"{db_name}_backup_{timestamp}.db"
            shutil.copy2(source_path, backup_path)
            return {"success": True, "backup_file": backup_path, "message": "Backup SQLite creado exitosamente"}
        
        elif db_type == "postgresql":
            # Para PostgreSQL, usar pg_dump
            import subprocess
            db_config = config.get('database', {})
            pg_dump_cmd = [
                "pg_dump",
                "-h", db_config.get('host'),
                "-p", str(db_config.get('port', 5432)),
                "-U", db_config.get('user'),
                "-f", f"ipcontroller_backup_{timestamp}.sql",
                db_config.get('name')
            ]
            
            # Establecer variable de entorno para la contraseña
            env = os.environ.copy()
            env['PGPASSWORD'] = db_config.get('password', '')
            
            result = subprocess.run(pg_dump_cmd, env=env, capture_output=True, text=True)
            
            if result.returncode == 0:
                return {
                    "success": True, 
                    "backup_file": f"ipcontroller_backup_{timestamp}.sql", 
                    "message": "Backup PostgreSQL creado exitosamente"
                }
            else:
                return {
                    "success": False, 
                    "message": f"Error al crear backup PostgreSQL: {result.stderr}"
                }
        
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al crear backup: {str(e)}"
        )

def _run_alembic_upgrade(target_url: str) -> None:
    """Corre la cadena completa de migraciones contra una URL distinta a la
    configurada en config.yaml (ver alembic/env.py)."""
    previous = os.environ.get("ALEMBIC_OVERRIDE_DATABASE_URL")
    os.environ["ALEMBIC_OVERRIDE_DATABASE_URL"] = target_url
    try:
        alembic_cfg = AlembicConfig(ALEMBIC_INI_PATH)
        alembic_command.upgrade(alembic_cfg, "head")
    finally:
        if previous is None:
            os.environ.pop("ALEMBIC_OVERRIDE_DATABASE_URL", None)
        else:
            os.environ["ALEMBIC_OVERRIDE_DATABASE_URL"] = previous


def _copy_all_data(source_url: str, target_url: str) -> list[dict]:
    """Copia todas las filas de source_url a target_url preservando las
    primary keys (upsert por PK, no inserta IDs nuevos), en el orden que
    respeta las dependencias de foreign key. Si el destino es PostgreSQL,
    al final resetea las secuencias para que el primer INSERT nuevo de la
    app no choque con un ID ya usado -- SQLite no lo necesita, su
    autoincrement toma siempre max(rowid)+1 dinamicamente, sin un contador
    separado que se pueda desincronizar. Funciona en cualquier sentido
    (sqlite->postgresql o postgresql->sqlite). Devuelve
    [{"name": tabla, "rows": N}, ...].
    """
    source_engine = create_engine(source_url)
    target_engine = create_engine(target_url)
    target_is_postgres = target_engine.dialect.name == "postgresql"
    insert_ = pg_insert if target_is_postgres else sqlite_insert
    results = []
    try:
        with source_engine.connect() as src_conn, target_engine.begin() as tgt_conn:
            for table in Base.metadata.sorted_tables:
                rows = src_conn.execute(table.select()).mappings().all()
                pk_cols = [c.name for c in table.primary_key.columns]
                for row in rows:
                    values = dict(row)
                    stmt = insert_(table).values(**values)
                    if pk_cols:
                        update_cols = {c: stmt.excluded[c] for c in values if c not in pk_cols}
                        if update_cols:
                            stmt = stmt.on_conflict_do_update(index_elements=pk_cols, set_=update_cols)
                        else:
                            stmt = stmt.on_conflict_do_nothing(index_elements=pk_cols)
                    tgt_conn.execute(stmt)

                if target_is_postgres and "id" in table.c:
                    # El 3er argumento (is_called) es clave: si la tabla esta
                    # vacia, MAX(id) es NULL y hay que decirle a la secuencia
                    # que "1" todavia NO fue consumido (is_called=false) para
                    # que el primer INSERT nuevo obtenga id=1 -- sin esto,
                    # setval(seq, 1) por defecto asume is_called=true y el
                    # primer INSERT nuevo arranca en id=2, desincronizando
                    # los IDs entre origen y destino desde la primera fila.
                    tgt_conn.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table.name}), 1), "
                        f"(SELECT MAX(id) FROM {table.name}) IS NOT NULL)"
                    ))
                results.append({"name": table.name, "rows": len(rows)})
    finally:
        source_engine.dispose()
        target_engine.dispose()
    return results


@router.post("/database/migrate", response_model=MigrationResult)
def migrate_database(
    target_config: DatabaseConfigUpdate,
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Migrar de la base actual a una base destino de otro tipo (SQLite <->
    PostgreSQL, en cualquier sentido): crea el esquema completo (misma
    cadena de Alembic que cualquier instalacion nueva) y copia todos los
    datos. Si algo falla, config.yaml no se toca y la app sigue funcionando
    contra la base original intacta."""
    current_config = load_config()
    current_db = current_config.get('database', {})
    current_type = current_db.get('type', 'sqlite')
    target_config = _with_stored_password(target_config, current_config)

    if target_config.type == current_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La base destino ya es del mismo tipo que la actual ('{current_type}')."
        )

    backup_result = create_database_backup(current_user, db)

    test_result = test_database_connection(
        target_config.type, target_config.host, target_config.port,
        target_config.user, target_config.password, target_config.name
    )
    if not test_result.success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No se puede conectar a la base de datos destino: {test_result.message}"
        )

    target_url = build_database_url(
        target_config.type, target_config.host, target_config.port,
        target_config.user, target_config.password, target_config.name
    )
    source_url = build_database_url(
        current_type, current_db.get('host'), current_db.get('port'),
        current_db.get('user'), current_db.get('password'), current_db.get('name')
    )

    try:
        _run_alembic_upgrade(target_url)
        tables = _copy_all_data(source_url, target_url)
    except Exception as e:
        logger.exception("Migración de base de datos fallida, config.yaml no se modificó")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"La migración falló y no se completó: {str(e)}. "
                   f"La aplicación sigue funcionando normalmente con la base de datos original."
        )

    # Recien ahora, con el esquema creado y los datos copiados, se actualiza
    # config.yaml para que apunte a la base nueva.
    config = load_config()
    config['database'] = target_config.model_dump(exclude_unset=True)
    save_config(config)

    return MigrationResult(
        success=True,
        message=f"Migración completa. Reiniciá el backend para que empiece a usar {DB_TYPE_LABELS.get(target_config.type, target_config.type)}.",
        tables=[{"name": t["name"], "rows": t["rows"]} for t in tables],
        backup_file=backup_result.get("backup_file"),
    )


@router.get("/database/dual-write/status", response_model=DualWriteStatus)
def get_dual_write_status(current_user = Depends(get_current_admin_user)):
    """Estado de la escritura dual hacia la base secundaria (ver
    app/core/database.py para los listeners que replican cada escritura)."""
    config = load_config()
    secondary = config.get('database', {}).get('secondary')
    last_error, last_error_at = get_dual_write_error_state()
    return DualWriteStatus(
        enabled=bool(secondary and secondary.get('enabled')),
        target=DatabaseConfigPublic(**_public_db_config(secondary)) if secondary else None,
        last_error=last_error,
        last_error_at=last_error_at,
    )


@router.post("/database/dual-write/enable", response_model=MigrationResult)
def enable_dual_write(
    target_config: DatabaseConfigUpdate,
    current_user = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Habilita la escritura dual: migra (o resincroniza, si ya se habia
    migrado antes) hacia el destino y lo guarda como base secundaria en
    config.yaml. Requiere reiniciar el backend para que los listeners de
    replica se activen. Funciona en cualquier sentido (la secundaria debe
    ser simplemente de un tipo distinto al de la base principal actual)."""
    config = load_config()
    current_db = config.get('database', {})
    target_config = _with_stored_password(target_config, config)
    if target_config.type == current_db.get('type'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"La base secundaria debe ser de un tipo distinto a la principal actual ('{current_db.get('type')}')."
        )

    test_result = test_database_connection(
        target_config.type, target_config.host, target_config.port,
        target_config.user, target_config.password, target_config.name
    )
    if not test_result.success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No se puede conectar a la base secundaria: {test_result.message}"
        )

    target_url = build_database_url(
        target_config.type, target_config.host, target_config.port,
        target_config.user, target_config.password, target_config.name
    )
    source_url = build_database_url(
        current_db.get('type'), current_db.get('host'), current_db.get('port'),
        current_db.get('user'), current_db.get('password'), current_db.get('name')
    )

    try:
        _run_alembic_upgrade(target_url)
        tables = _copy_all_data(source_url, target_url)
    except Exception as e:
        logger.exception("No se pudo preparar la base secundaria para escritura dual")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"No se pudo preparar la base secundaria: {str(e)}"
        )

    config['database']['secondary'] = {**target_config.model_dump(exclude_unset=True), "enabled": True}
    save_config(config)
    clear_dual_write_error_state()

    return MigrationResult(
        success=True,
        message="Base secundaria preparada. Reiniciá el backend para activar la escritura dual.",
        tables=[{"name": t["name"], "rows": t["rows"]} for t in tables],
    )


@router.post("/database/dual-write/disable")
def disable_dual_write(current_user = Depends(get_current_admin_user)):
    """Apaga el espejo hacia la base secundaria, sin tocar la base principal."""
    config = load_config()
    if config.get('database', {}).get('secondary'):
        config['database']['secondary']['enabled'] = False
        save_config(config)
    return {"success": True, "message": "Escritura dual deshabilitada. Reiniciá el backend para aplicar el cambio."}


@router.post("/database/dual-write/resync", response_model=MigrationResult)
def resync_dual_write(
    current_user = Depends(get_current_admin_user),
):
    """Vuelve a copiar todos los datos hacia la base secundaria para
    corregir cualquier drift (ej. despues de una caida temporal de la
    base secundaria)."""
    config = load_config()
    current_db = config.get('database', {})
    secondary = current_db.get('secondary')
    if not secondary or not secondary.get('enabled'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La escritura dual no está habilitada."
        )

    source_url = build_database_url(
        current_db.get('type'), current_db.get('host'), current_db.get('port'),
        current_db.get('user'), current_db.get('password'), current_db.get('name')
    )
    target_url = build_database_url(
        secondary.get('type'), secondary.get('host'), secondary.get('port'),
        secondary.get('user'), secondary.get('password'), secondary.get('name')
    )

    try:
        # Primero el esquema: si la secundaria quedo en una revision vieja
        # (ej. se actualizo la app), la copia y el espejo fallarian por
        # columnas faltantes.
        _run_alembic_upgrade(target_url)
        tables = _copy_all_data(source_url, target_url)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Falló la resincronización: {str(e)}"
        )

    clear_dual_write_error_state()

    return MigrationResult(
        success=True,
        message="Resincronización completa.",
        tables=[{"name": t["name"], "rows": t["rows"]} for t in tables],
    )


@router.post("/database/cutover")
def cutover_to_secondary(current_user = Depends(get_current_admin_user)):
    """Paso final de la transición: la base secundaria pasa a ser la
    principal, se apaga el espejo. Requiere reiniciar el backend."""
    config = load_config()
    secondary = config.get('database', {}).get('secondary')
    if not secondary or not secondary.get('enabled'):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No hay una base secundaria habilitada para pasar a principal."
        )

    new_primary = {k: v for k, v in secondary.items() if k != "enabled"}
    config['database'] = new_primary
    save_config(config)

    return {
        "success": True,
        "message": f"'{new_primary.get('type')}' pasó a ser la base principal. Reiniciá el backend para que tome efecto.",
    }