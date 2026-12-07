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

VERSION_ESQUEMA = 6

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

_ESQUEMA_V2 = """
CREATE TABLE asignaciones (
    id TEXT PRIMARY KEY,
    grupo_id TEXT NOT NULL REFERENCES grupos(id) ON DELETE CASCADE,
    titulo TEXT NOT NULL,
    caso_id TEXT,
    nivel INTEGER NOT NULL CHECK (nivel IN (1, 2, 3)),
    modo TEXT NOT NULL CHECK (modo IN ('practica', 'examen')),
    abre_en REAL,
    cierra_en REAL,
    intentos_max INTEGER NOT NULL DEFAULT 1,
    tiempo_limite_min INTEGER,
    resultado_al_cierre INTEGER NOT NULL DEFAULT 0,
    creada_por TEXT REFERENCES usuarios(id) ON DELETE SET NULL,
    creada_en REAL NOT NULL
);
CREATE TABLE intentos (
    sesion_id TEXT PRIMARY KEY,
    asignacion_id TEXT NOT NULL REFERENCES asignaciones(id) ON DELETE CASCADE,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    iniciado_en REAL NOT NULL,
    terminado_en REAL
);
CREATE INDEX idx_intentos_asignacion ON intentos(asignacion_id, usuario_id);
CREATE INDEX idx_asignaciones_grupo ON asignaciones(grupo_id);
ALTER TABLE consultas ADD COLUMN asignacion_id TEXT REFERENCES asignaciones(id) ON DELETE SET NULL;
"""

# v3: de dónde viene cada resultado. «importada» = historial local subido por el propio estudiante (el docente no lo ve).
_ESQUEMA_V3 = """
ALTER TABLE consultas ADD COLUMN origen TEXT NOT NULL DEFAULT 'servidor';
"""

# v4: casos clínicos escritos por docentes (AGENTS.md §26). `datos` es el formulario ya limpio, en JSON.
_ESQUEMA_V4 = """
CREATE TABLE casos_docente (
    id TEXT PRIMARY KEY,
    docente_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    datos TEXT NOT NULL,
    archivado INTEGER NOT NULL DEFAULT 0,
    creado_en REAL NOT NULL,
    actualizado_en REAL NOT NULL
);
CREATE INDEX idx_casos_docente ON casos_docente(docente_id, actualizado_en);
"""

# v5: peso de cada tarea en la nota final del grupo (AGENTS.md §28).
_ESQUEMA_V5 = """
ALTER TABLE asignaciones ADD COLUMN peso INTEGER NOT NULL DEFAULT 1;
"""

# v6: enlaces para restablecer la contraseña (AGENTS.md §29). Solo se guarda el SHA-256 del token.
_ESQUEMA_V6 = """
CREATE TABLE restablecimientos (
    token_hash TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    creado_en REAL NOT NULL,
    expira_en REAL NOT NULL,
    usado_en REAL
);
CREATE INDEX idx_restablecimientos_usuario ON restablecimientos(usuario_id);
"""

# Pasos de migración en orden: el paso N lleva el esquema de la versión N-1 a la N.
_MIGRACIONES = [_ESQUEMA_V1, _ESQUEMA_V2, _ESQUEMA_V3, _ESQUEMA_V4, _ESQUEMA_V5, _ESQUEMA_V6]


def ahora() -> float:
    return time.time()


def nuevo_id() -> str:
    return uuid.uuid4().hex


def _migrar(con: sqlite3.Connection) -> None:
    version = con.execute("PRAGMA user_version").fetchone()[0]
    for numero, script in enumerate(_MIGRACIONES, start=1):
        if version >= numero:
            continue
        try:
            con.executescript(f"BEGIN;{script}PRAGMA user_version = {numero};COMMIT;")
        except sqlite3.OperationalError:
            # Otra petición hizo este paso a la vez: si ya está hecho, no hay nada que hacer.
            con.rollback()
            if con.execute("PRAGMA user_version").fetchone()[0] < numero:
                raise
        version = numero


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
