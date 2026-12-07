"""Rutas de cuentas: registro, acceso, grupos del estudiante y su historial (AGENTS.md §23)."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import assign, auth, config, correo, db, urgencias
from .plazos import resultado_oculto

router = APIRouter(prefix="/api")


class RegistroIn(BaseModel):
    email: str = Field(max_length=254)
    nombre: str = Field(max_length=200)
    clave: str = Field(max_length=500)
    codigo_invitacion: str | None = Field(default=None, max_length=64)
    codigo_grupo: str | None = Field(default=None, max_length=16)


class AccesoIn(BaseModel):
    email: str = Field(max_length=254)
    clave: str = Field(max_length=500)


class UnirseIn(BaseModel):
    codigo: str = Field(min_length=1, max_length=16)


class BorrarCuentaIn(BaseModel):
    clave: str = Field(max_length=500)


def ip_de(request: Request) -> str:
    return request.client.host if request.client else ""


def nombre_de_caso(caso_id: str) -> str:
    """Nombre legible de un caso (su diagnóstico). Solo se usa para mostrar resultados ya terminados."""
    try:
        c = urgencias.buscar_caso(caso_id) if caso_id.startswith("u_") else assign.obtener_caso(caso_id)
    except Exception:  # noqa: BLE001 - un caso que ya no existe no debe romper el historial
        c = None
    return c["diagnostico"] if c else caso_id


@router.get("/auth/yo")
def quien_soy(request: Request):
    """Modo de cuentas y usuario actual. Responde también con las cuentas apagadas (la interfaz lo usa para decidir)."""
    return {
        "modo": config.AUTH_MODE if auth.cuentas_activas() else "off", "usuario": auth.usuario_actual(request),
        "recuperacion": auth.cuentas_activas() and correo.activo(),  # si la interfaz puede ofrecer «¿Olvidaste tu contraseña?»
    }


@router.post("/auth/registro")
def registro(body: RegistroIn, request: Request, response: Response):
    auth.exigir_cuentas()
    usuario, token = auth.registrar(
        body.email, body.nombre, body.clave, ip_de(request), body.codigo_invitacion, body.codigo_grupo
    )
    auth.poner_cookie(response, token)
    return {"usuario": usuario}


@router.post("/auth/login")
def acceso(body: AccesoIn, request: Request, response: Response):
    auth.exigir_cuentas()
    usuario, token = auth.iniciar_sesion(body.email, body.clave, ip_de(request))
    auth.poner_cookie(response, token)
    return {"usuario": usuario}


@router.post("/auth/logout")
def salir(request: Request, response: Response):
    auth.cerrar_sesion(request.cookies.get(auth.COOKIE))
    auth.quitar_cookie(response)
    return {"ok": True}


@router.delete("/auth/cuenta")
def borrar_cuenta(body: BorrarCuentaIn, response: Response, usuario: dict = Depends(auth.requerir_usuario)):
    """El estudiante borra su cuenta y TODOS sus resultados (con su contraseña como confirmación)."""
    if usuario["rol"] != "estudiante":
        raise HTTPException(403, "Pide a un administrador que borre esta cuenta.")
    with db.conexion() as con:
        fila = con.execute("SELECT clave_hash FROM usuarios WHERE id = ?", (usuario["id"],)).fetchone()
        if not fila or not auth.verificar_clave(body.clave, fila["clave_hash"]):
            raise HTTPException(401, "La contraseña no es correcta.")
        con.execute("DELETE FROM usuarios WHERE id = ?", (usuario["id"],))  # en cascada: accesos, grupos y consultas
    auth.quitar_cookie(response)
    return {"ok": True}


@router.post("/grupos/unirse")
def unirse(body: UnirseIn, usuario: dict = Depends(auth.requerir_usuario)):
    return {"grupo": auth.unirse_a_grupo(usuario, body.codigo)}


@router.get("/mis-grupos")
def mis_grupos(usuario: dict = Depends(auth.requerir_usuario)):
    with db.conexion() as con:
        filas = con.execute(
            "SELECT g.id, g.nombre, u.nombre AS docente FROM miembros m JOIN grupos g ON g.id = m.grupo_id "
            "JOIN usuarios u ON u.id = g.docente_id WHERE m.usuario_id = ? AND g.archivado = 0 ORDER BY g.nombre",
            (usuario["id"],),
        ).fetchall()
    return {"grupos": [dict(f) for f in filas]}


@router.get("/mis-consultas")
def mis_consultas(usuario: dict = Depends(auth.requerir_usuario)):
    with db.conexion() as con:
        filas = con.execute(
            "SELECT c.id, c.modo, c.caso_id, c.nivel, c.puntaje, c.aprobado, c.diagnostico_correcto, c.terminada_en, "
            "c.asignacion_id, a.titulo AS tarea, a.abre_en, a.cierra_en, a.resultado_al_cierre FROM consultas c "
            "LEFT JOIN asignaciones a ON a.id = c.asignacion_id WHERE c.usuario_id = ? ORDER BY c.terminada_en DESC LIMIT 100",
            (usuario["id"],),
        ).fetchall()
    salida = []
    for f in filas:
        oculto = bool(f["asignacion_id"]) and f["tarea"] is not None and resultado_oculto(f)
        salida.append({
            "id": f["id"], "modo": f["modo"], "nivel": f["nivel"], "terminada_en": f["terminada_en"], "tarea": f["tarea"],
            # Si el docente publica al cierre, ni el puntaje ni el nombre del caso (es el diagnóstico) salen antes.
            "oculto": oculto,
            "caso": f"Tarea: {f['tarea']}" if oculto else nombre_de_caso(f["caso_id"]),
            "puntaje": None if oculto else f["puntaje"],
            "aprobado": None if oculto else bool(f["aprobado"]),
            "diagnostico_correcto": None if (oculto or f["diagnostico_correcto"] is None) else bool(f["diagnostico_correcto"]),
        })
    return {"consultas": salida}
