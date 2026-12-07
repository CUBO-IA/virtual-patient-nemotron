"""Base de datos SQLite: cuentas, grupos y resultados de las consultas (AGENTS.md §23).

Sin dependencias nuevas (sqlite3 viene con Python). Una conexión por operación: las rutas que la usan son
funciones normales (`def`), que FastAPI ejecuta en un hilo aparte, así que no bloquean el bucle de eventos.
El esquema se crea solo la primera vez y se versiona con `PRAGMA user_version`.
"""
import contextlib
import sqlite3
import time
import uuid

from . import config

VERSION_ESQUEMA = 1

_ESQUEMA_V1 = """
CREATE TABLE usuarios (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    nombre TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('estudiante', 'docente', 'admin')),
    clave_hash TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1,
    creado_en REAL NOT NULL
);
CREATE TABLE accesos (
    token_hash TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creado_en REAL NOT NULL,
    expira_en REAL NOT NULL
);
CREATE TABLE invitaciones (
    codigo TEXT PRIMARY KEY,
    rol TEXT NOT NULL CHECK (rol IN ('docente', 'admin')),
    creada_por TEXT REFERENCES usuarios(id) ON DELETE SET NULL,
    usada_por TEXT REFERENCES usuarios(id) ON DELETE SET NULL,
    creada_en REAL NOT NULL,
    expira_en REAL NOT NULL
);
CREATE TABLE grupos (
    id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    docente_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    codigo TEXT NOT NULL UNIQUE,
    archivado INTEGER NOT NULL DEFAULT 0,
    creado_en REAL NOT NULL
);
CREATE TABLE miembros (
    grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    unido_en REAL NOT NULL,
    PRIMARY KEY (grupo_id, usuario_id)
);
CREATE TABLE consultas (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    modo TEXT NOT NULL,
    caso_id TEXT NOT NULL,
    nivel INTEGER,
    puntaje INTEGER NOT NULL,
    aprobado INTEGER NOT NULL,
    diagnostico_correcto INTEGER,
    preguntas INTEGER NOT NULL,
    pistas INTEGER NOT NULL,
    signos_tomados INTEGER NOT NULL,
    duracion_seg INTEGER,
    detalle TEXT NOT NULL,
    creada_en REAL NOT NULL,
    terminada_en REAL NOT NULL
);
CREATE INDEX idx_consultas_usuario ON consultas(usuario_id, terminada_en);
CREATE INDEX idx_miembros_usuario ON miembros(usuario_id);
CREATE INDEX idx_accesos_usuario ON accesos(usuario_id);
"""


def ahora() -> float:
    return time.time()


def nuevo_id() -> str:
    return uuid.uuid4().hex


def _migrar(con: sqlite3.Connection) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:
        try:
            con.executescript("BEGIN;" + _ESQUEMA_V1 + f"PRAGMA user_version = {VERSION_ESQUEMA};COMMIT;")
        except sqlite3.OperationalError:
            # Otra petición creó el esquema a la vez: si ya existe, no hay nada que hacer.
            con.rollback()
            if con.execute("PRAGMA user_version").fetchone()[0] < 1:
                raise


@contextlib.contextmanager
def conexion():
    """Conexión con claves foráneas y confirmación automática (revierte si hay error)."""
    ruta = config.DB_PATH
    ruta.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta, timeout=10)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA foreign_keys = ON")
        _migrar(con)
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
