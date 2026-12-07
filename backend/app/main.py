import asyncio
import json
import random
import time
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse

from . import asignaciones, assign, auth, avatars, config, consultas, cuentas, db, docente, evaluate, explicar, habla, llm, casos_docente, niveles, notas, progreso, recuperacion, prompts, rag, seguimiento, sessions, signos, tts_service, urgencias
from .models import ChatIn, ExplicarIn, FinishIn, PruebasRequestIn, SessionCreateIn, TriajeIn

app = FastAPI(title="Paciente Virtual")
_tareas_de_fondo: set = set()  # referencias para que el recolector no cancele las tareas


@app.on_event("startup")
async def _calentar_modelos():
    """Carga el modelo de lenguaje (y el de embeddings si el RAG está activo) sin bloquear el arranque."""
    if not config.CALENTAR_MODELOS:
        return

    async def calentar():
        await llm.calentar()
        if config.RAG_ENABLED:
            await rag.embed_query("calentamiento")

    t = asyncio.create_task(calentar())
    _tareas_de_fondo.add(t)
    t.add_done_callback(_tareas_de_fondo.discard)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"], allow_credentials=True)
app.include_router(cuentas.router)
app.include_router(docente.router)
app.include_router(asignaciones.router)
app.include_router(progreso.router)
app.include_router(casos_docente.router)
app.include_router(notas.router)
app.include_router(recuperacion.router)


def _sse(data: dict, event: str | None = None) -> str:
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _get_session(session_id: str) -> sessions.Session:
    s = sessions.get(session_id)
    if not s:
        raise HTTPException(404, "Sesión no encontrada. Pulsa «Nuevo paciente».")
    return s


@app.get("/health")
@app.get("/api/health")
async def health():
    info = await llm.health()
    try:
        personas, casos = assign.counts()
        info.update(personas=personas, casos=casos, datos=True)
    except FileNotFoundError as e:
        info.update(datos=False, error=str(e))
    info["rag"] = await rag.health()
    info["niveles"] = niveles.health()
    info["catalogos"] = seguimiento.catalogos_ok()
    info["seguimiento_demo"] = config.SEGUIMIENTO_DEMO
    info["urgencias"] = urgencias.disponible()
    info["cuentas"] = config.AUTH_MODE if auth.cuentas_activas() else "off"
    info["ok"] = info["ollama"] and info["modelo_disponible"] and info["datos"] and info["niveles"]
    return info


@app.get("/api/catalogo/pruebas")
async def catalogo_pruebas():
    """Catálogo único para todos los casos. No indica qué prueba es pertinente en cada uno."""
    try:
        return seguimiento.catalogo_pruebas_publico()
    except Exception as e:
        raise HTTPException(503, f"No se pudo cargar el catálogo de pruebas: {e}")


@app.get("/api/catalogo/formulario")
async def catalogo_formulario():
    """Medicamentos, indicaciones y disposiciones para el plan de tratamiento."""
    try:
        return seguimiento.formulario_publico()
    except Exception as e:
        raise HTTPException(503, f"No se pudo cargar el formulario: {e}")


@app.get("/api/niveles")
async def obtener_niveles():
    try:
        return niveles.cargar_niveles()
    except Exception as e:
        raise HTTPException(503, f"No se pudo cargar la configuración de niveles: {e}")


def _paciente_publico(persona: dict, caso: dict) -> dict:
    """Datos de la persona que ve el cliente desde el inicio. Peso y estatura no revelan el diagnóstico
    (los signos vitales sí podrían: salen solo por /signos)."""
    return {
        "nombre": persona["nombre"],
        "edad": persona["edad"],
        "sexo": persona["sexo"],
        "ocupacion": persona["ocupacion"],
        "departamento": persona["departamento"],
        "municipio": persona["municipio"],
        "estado_civil": persona.get("estado_civil"),
        "nivel_educativo": persona.get("nivel_educativo"),
        "hogar": persona.get("hogar"),
        "avatar_url": avatars.avatar_url(persona),
        "habla": habla.obtener_habla(persona),
        "antropometria": signos.antropometria(persona, caso),
    }


def _payload_consulta(s: sessions.Session, reanudada: bool = False) -> dict:
    """Lo que el cliente recibe al empezar (o retomar) una consulta. Nada del contenido oculto del caso."""
    cfg_nivel = s.nivel
    guia = niveles.guia_publica() if cfg_nivel.get("guia_anamnesis") else None
    datos = {
        "session_id": s.id,
        "paciente": _paciente_publico(s.persona, s.caso),
        "motivo_consulta": s.caso["motivo_consulta"],
        "signos_vitales": signos.activo(s.caso),
        "nivel": {
            "id": cfg_nivel["id"],
            "nombre": cfg_nivel["nombre"],
            "max_preguntas": cfg_nivel.get("max_preguntas"),
            "pistas": cfg_nivel.get("pistas"),
            "guia_anamnesis": guia,
            "diferenciales_requeridos": cfg_nivel.get("diferenciales_requeridos", 0),
        },
        # Qué módulos de SEGUIMIENTO.md están activos en esta sesión (nada del contenido del caso).
        "modulos": {
            "pruebas": s.modulos_activos.get("pruebas") or False,
            "plan": bool(s.modulos_activos.get("plan")),
            "seguimiento": bool(s.modulos_activos.get("seguimiento")),
        },
        "revision_clinica": seguimiento.resumen_revision(s.caso),
        "origen": s.caso.get("origen", "plataforma"),  # «docente»: caso escrito por un docente, sin revisión clínica de la plataforma
    }
    if s.asignacion_id:
        datos["asignacion"] = asignaciones.descripcion_de_sesion(s)
    if reanudada:
        datos["reanudada"] = True
        datos["mensajes"] = [{"role": m["role"], "content": m["content"]} for m in s.mensajes]
        datos["signos_tomados"] = s.signos_tomados
    return datos


def _elegir_urgencias(caso_id: str | None) -> tuple[dict, dict]:
    """Caso de urgencias (el pedido o uno al azar) y una persona compatible. Lanza HTTPException si no se puede."""
    try:
        caso = urgencias.elegir_caso(caso_id)
        personas, _ = assign._load()
        compatibles = [p for p in personas if assign._compatible(p, caso)]
        if not compatibles:
            raise urgencias.UrgenciasError(503, "No hay paciente compatible para este caso de urgencias.")
    except urgencias.UrgenciasError as e:
        raise HTTPException(e.status, e.mensaje)
    return caso, random.choice(compatibles)


def _payload_urgencias(s: sessions.Session, reanudada: bool = False) -> dict:
    """Lo que el cliente recibe al empezar (o retomar) una sesión de urgencias. Nada de `urgencia` salvo lo público."""
    datos = {
        "session_id": s.id,
        "modo": "urgencias",
        "paciente": _paciente_publico(s.persona, s.caso),
        "motivo_consulta": s.caso["motivo_consulta"],
        "signos_vitales": signos.activo(s.caso),
        **urgencias.datos_publicos(s.caso),
    }
    if s.asignacion_id:
        datos["asignacion"] = asignaciones.descripcion_de_sesion(s)
    if reanudada:
        # El reloj sigue corriendo en el servidor mientras la página estuvo cerrada
        limite = s.caso["urgencia"]["tiempo_limite_seg"]
        datos["reanudada"] = True
        datos["mensajes"] = [{"role": m["role"], "content": m["content"]} for m in s.mensajes]
        datos["signos_tomados"] = s.signos_tomados
        datos["restante_seg"] = max(0, int(limite - (time.time() - (s.iniciada_en or time.time()))))
    return datos


def _iniciar_tarea(usuario: dict, asignacion_id: str) -> dict:
    """Empieza (o retoma) una tarea o examen. El servidor decide el caso, el nivel y las reglas; el cliente no."""
    a = asignaciones.validar_inicio(usuario, asignacion_id)
    pendiente = asignaciones.intento_en_curso(usuario["id"], asignacion_id)
    if pendiente:
        previa = sessions.get(pendiente)
        if previa and not previa.finished:
            # recargó la página: sigue donde iba, sin gastar otro intento
            return _payload_urgencias(previa, reanudada=True) if previa.modo == "urgencias" else _payload_consulta(previa, reanudada=True)
    examen = a["modo"] == "examen"
    en_urgencias = asignaciones.es_de_urgencias(a["caso_id"])
    if en_urgencias:
        # El reloj (3 min), los límites y las pistas los fija el caso de urgencias, no la tarea
        cfg_nivel = {"id": 1}
        caso, persona = _elegir_urgencias(a["caso_id"])
    else:
        try:
            cfg_nivel = niveles.obtener_nivel(a["nivel"])
            if examen:
                cfg_nivel = asignaciones.reglas_examen(cfg_nivel)
            caso, persona = assign.sortear(caso_id=a["caso_id"], nivel=cfg_nivel, casos_recientes=[])
        except ValueError as e:
            raise HTTPException(422, str(e))
        except (FileNotFoundError, RuntimeError) as e:
            raise HTTPException(503, str(e))
    sid = db.nuevo_id()
    asignaciones.reservar_intento(sid, a["id"], usuario["id"], a["intentos_max"])
    try:
        s = sessions.create(
            caso, persona, nivel=cfg_nivel, modo="urgencias" if en_urgencias else "consulta", usuario_id=usuario["id"], id=sid,
            asignacion_id=a["id"], examen=examen,
            limite_seg=None if en_urgencias else (a["tiempo_limite_min"] * 60 if a["tiempo_limite_min"] else None),
            resultado_diferido=bool(a["resultado_al_cierre"]),
        )
    except Exception:
        asignaciones.liberar_intento(sid)
        raise
    return _payload_urgencias(s) if en_urgencias else _payload_consulta(s)


def _salida_finish(s: sessions.Session):
    """Resultado que ve el estudiante: completo, o solo la confirmación si el docente lo publica al cierre."""
    if s.resultado_diferido and asignaciones.sigue_abierta(s.asignacion_id):
        desc = asignaciones.descripcion_de_sesion(s) or {}
        return {"enviado": True, "titulo": desc.get("titulo"), "mensaje": "Entregaste tu consulta. Verás tu resultado cuando cierre el plazo."}
    return s.triaje if s.modo == "urgencias" else s.result


@app.post("/api/sessions")
async def crear_sesion(request: Request, body: SessionCreateIn | None = None):
    usuario = auth.usuario_actual(request)
    if config.AUTH_MODE == "obligatoria" and not usuario:
        raise HTTPException(401, "Inicia sesión para practicar.")
    usuario_id = usuario["id"] if usuario else None
    if body and body.asignacion_id:
        if not usuario:
            raise HTTPException(401, "Inicia sesión para hacer la tarea.")
        return await run_in_threadpool(_iniciar_tarea, usuario, body.asignacion_id)  # usa SQLite: fuera del bucle de eventos
    nivel_id = body.nivel if body else None
    caso_id = body.caso_id if body else None
    modo = body.modo if body else "consulta"
    if modo not in ("consulta", "urgencias"):
        raise HTTPException(422, "Modo no válido.")
    if modo == "urgencias":
        caso, persona = _elegir_urgencias(caso_id)
        s = sessions.create(caso, persona, nivel={"id": 1}, modo="urgencias", usuario_id=usuario_id)
        return _payload_urgencias(s)

    if nivel_id is not None and nivel_id not in (1, 2, 3):
        raise HTTPException(422, "Nivel debe ser 1, 2 o 3.")

    try:
        cfg_nivel = niveles.obtener_nivel(nivel_id)
    except Exception as e:
        raise HTTPException(503, f"Error cargando niveles: {e}")

    if caso_id and caso_id.startswith(casos_docente.PREFIJO):
        # Un caso de docente solo lo juega su autor (para probarlo); los estudiantes lo reciben desde una tarea.
        if not await run_in_threadpool(casos_docente.es_visible_para, usuario, caso_id):
            raise HTTPException(404, "No encontré ese caso.")
    try:
        recientes = sessions.casos_recientes_por_nivel(cfg_nivel["id"]) if caso_id is None else []
        caso, persona = assign.sortear(caso_id=caso_id, nivel=cfg_nivel, casos_recientes=recientes)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except (FileNotFoundError, RuntimeError) as e:
        raise HTTPException(503, str(e))

    s = sessions.create(caso, persona, nivel=cfg_nivel, modo=modo, usuario_id=usuario_id)
    return _payload_consulta(s)


@app.post("/api/sessions/{session_id}/signos")
async def tomar_signos(session_id: str):
    """El estudiante toma los signos vitales. Es la única vía por la que salen: no van en la creación de la sesión
    ni los dice el paciente. Repetir la toma da los mismos valores."""
    s = _get_session(session_id)
    if s.finished:
        raise HTTPException(409, "La consulta ya terminó. Pulsa «Nuevo paciente».")
    if not signos.activo(s.caso):
        raise HTTPException(404, "Este caso no incluye signos vitales.")
    s.signos_tomados = True
    sessions.guardar(s)
    return signos.valores_signos(s.id, s.caso["signos_vitales"])


@app.get("/api/sessions/{session_id}/pruebas")
async def ver_pruebas(session_id: str):
    """Pruebas ya obtenidas (sirve para recuperarlas al recargar la página)."""
    s = _get_session(session_id)
    if not s.modulos_activos.get("pruebas"):
        raise HTTPException(404, "Este caso no incluye pruebas.")
    return seguimiento.estado_pruebas(s)


@app.post("/api/sessions/{session_id}/pruebas")
async def pedir_pruebas(session_id: str, body: PruebasRequestIn):
    s = _get_session(session_id)
    try:
        resultado = seguimiento.solicitar_pruebas(s, body.ids)
    except seguimiento.SeguimientoError as e:
        raise HTTPException(e.status, e.mensaje)
    sessions.guardar(s)
    return resultado


@app.post("/api/sessions/{session_id}/chat")
async def chat(session_id: str, body: ChatIn):
    s = _get_session(session_id)
    if s.finished:
        raise HTTPException(409, "La consulta ya terminó. Pulsa «Nuevo paciente».")
    if s.busy:
        raise HTTPException(409, "El paciente aún está respondiendo.")
    if s.limite_seg and time.time() - s.creada_en >= s.limite_seg:
        raise HTTPException(409, "Se acabó el tiempo para entrevistar. Entrega tu diagnóstico.")
    if s.modo == "urgencias":
        try:
            urgencias.verificar_limites(s)
        except urgencias.UrgenciasError as e:
            raise HTTPException(e.status, e.mensaje)
    max_preguntas = s.nivel.get("max_preguntas")
    if max_preguntas is not None and s.preguntas_usadas >= max_preguntas:
        raise HTTPException(409, "Alcanzaste el límite de preguntas de este nivel. Pulsa «Terminar y diagnosticar».")

    texto = body.message.strip()
    if not texto:
        raise HTTPException(422, "Mensaje vacío.")

    s.lock()
    s.mensajes.append({"role": "user", "content": texto})
    n_antes = len(s.mensajes)
    sessions.guardar(s)

    async def gen():
        partial: list[str] = []
        crudo: list[str] = []
        nivel = habla.nivel_aspiracion(s.persona)
        try:
            tok_stream = llm.stream_chat(prompts.mensajes_paciente(s.persona, s.caso, s.mensajes, nivel=s.nivel))

            async def tap(stream):
                async for tok in stream:
                    crudo.append(tok)
                    yield tok

            # En pantalla la «j» de la aspiración solo se muestra desde el nivel 2 (en el 1 dificulta la lectura);
            # la voz la pronuncia siempre: `texto_voz` lleva el texto aspirado.
            mostrar_j = s.nivel.get("texto_aspirado", s.nivel.get("id") != 1)
            flujo = habla.aspirar_stream(tap(tok_stream), nivel) if mostrar_j else tap(tok_stream)
            async for tok in flujo:
                partial.append(tok)
                yield _sse({"token": tok})

            texto_limpio = "".join(crudo).strip()
            done_payload = {
                "done": True,
                "texto_original": texto_limpio,
                "texto_voz": habla.aspirar(texto_limpio, nivel) if nivel != "ninguna" else texto_limpio,
                "preguntas": {
                    "usadas": s.preguntas_usadas,
                    "max": s.nivel.get("max_preguntas"),
                },
            }
            if s.nivel.get("guia_anamnesis"):
                msg_usuarios = [m["content"] for m in s.mensajes if m["role"] == "user"]
                done_payload["guia_cubierta"] = niveles.calcular_guia_cubierta(msg_usuarios)

            yield _sse(done_payload)
        except llm.LLMError as e:
            yield _sse({"error": str(e)}, event="error")
        finally:
            respuesta_cruda = "".join(crudo).strip()
            respuesta_aspirada = "".join(partial).strip()
            if respuesta_cruda:
                # Se guarda en el historial el texto original para no contaminar el contexto del modelo (§7)
                s.mensajes.append({"role": "assistant", "content": respuesta_cruda})
            elif respuesta_aspirada:
                s.mensajes.append({"role": "assistant", "content": respuesta_aspirada})
            elif len(s.mensajes) == n_antes:
                s.mensajes.pop()  # sin respuesta: se quita la pregunta para no dejar el historial inconsistente
            s.unlock()
            sessions.guardar(s)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/sessions/{session_id}/triaje")
async def enviar_triaje(session_id: str, body: TriajeIn):
    s = _get_session(session_id)
    if s.modo != "urgencias":
        raise HTTPException(404, "Esta sesión no es de urgencias.")
    if s.busy:
        raise HTTPException(409, "El paciente aún está respondiendo.")
    try:
        s.triaje = urgencias.calcular_triaje(s, body.prioridad, body.accion)
    except urgencias.UrgenciasError as e:
        raise HTTPException(e.status, e.mensaje)
    s.finished = True
    sessions.guardar(s)
    consultas.registrar(s, s.triaje)
    return _salida_finish(s)  # con «resultado al cierre» solo la confirmación, como en /finish


@app.post("/api/sessions/{session_id}/pista")
async def pedir_pista(session_id: str):
    s = _get_session(session_id)
    if s.finished:
        raise HTTPException(409, "La consulta ya terminó.")
    if s.busy:
        raise HTTPException(409, "El paciente aún está respondiendo.")
    if s.modo == "urgencias" and s.pistas_usadas >= urgencias.MAX_PISTAS:
        raise HTTPException(409, "Ya usaste las dos pistas disponibles en este modo.")

    pistas_cfg = s.nivel.get("pistas", {})
    if not pistas_cfg.get("permitidas", True):
        raise HTTPException(403, "Este nivel no permite pistas.")

    penalizacion = pistas_cfg.get("penalizacion", 0.5)
    max_pistas = pistas_cfg.get("max")
    if max_pistas is not None and s.pistas_usadas >= max_pistas:
        return {
            "pista": "Alcanzaste el número máximo de pistas para este nivel.",
            "disponible": False,
            "nivel": 0,
            "pistas_usadas": s.pistas_usadas,
            "penalizacion": penalizacion,
        }

    pistas = s.caso.get("pistas", [])
    if not pistas:
        return {
            "pista": "No hay pistas disponibles para este caso.",
            "disponible": False,
            "nivel": 0,
            "pistas_usadas": s.pistas_usadas,
            "penalizacion": penalizacion,
        }

    texto_usuario = evaluate.norm(" . ".join(m["content"] for m in s.mensajes if m["role"] == "user"))
    items_preguntados = {
        it["id"] for it in s.caso.get("lista_verificacion", [])
        if evaluate._hit(it["keywords"], texto_usuario)
    }

    pendiente = None
    for p in pistas:
        if p["item"] not in items_preguntados:
            pendiente = p
            break

    if not pendiente:
        return {
            "pista": "Ya preguntaste lo esencial. Revisa si falta algo más.",
            "disponible": False,
            "nivel": 0,
            "pistas_usadas": s.pistas_usadas,
            "penalizacion": penalizacion,
        }

    item_id = pendiente["item"]
    nivel_actual = s.nivel_por_item.get(item_id, 0)
    nuevo_nivel = min(nivel_actual + 1, 3)
    s.nivel_por_item[item_id] = nuevo_nivel
    s.pistas_usadas += 1
    sessions.guardar(s)

    texto_pista = pendiente.get(f"nivel_{nuevo_nivel}", "")
    return {
        "pista": texto_pista,
        "disponible": True,
        "nivel": nuevo_nivel,
        "item": item_id,
        "pistas_usadas": s.pistas_usadas,
        "penalizacion": penalizacion,
    }


@app.get("/api/glosario")
async def obtener_glosario():
    glosario_path = config.DATA_DIR / "glosario.json"
    if glosario_path.exists():
        try:
            return json.loads(glosario_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


async def _audio_paciente(session_id: str, texto: str) -> Response:
    """Sintetiza la respuesta del paciente. El navegador la pide por GET para poder
    llamar a play() en el mismo clic; un fetch previo pierde el permiso de audio."""
    s = _get_session(session_id)
    limpio = (texto or "").strip()
    if not limpio:
        raise HTTPException(422, "Texto vacío.")
    if len(limpio) > 4000:
        raise HTTPException(422, "El texto es demasiado largo para leerlo en voz alta.")
    voz, perfil = tts_service.voz_y_perfil_persona(s.persona)
    cabeceras = {"Cache-Control": "private, max-age=3600"}
    guardado = tts_service.desde_cache(limpio, voz, perfil)
    if guardado is not None:  # volver a escuchar un mensaje es instantáneo
        return Response(content=guardado, media_type="audio/mpeg", headers=cabeceras)

    # El audio se reenvía a medida que Edge TTS lo produce: empieza a sonar tras el primer trozo (≈0,7 s) en vez de
    # esperar el MP3 completo. Se espera aquí al primer trozo para poder responder 422/503 si el servicio falla.
    trozos = tts_service.stream_audio(limpio, voz, perfil)
    try:
        primero = await trozos.__anext__()
    except ValueError as e:
        raise HTTPException(422, str(e))
    except StopAsyncIteration:
        raise HTTPException(503, "No se pudo generar la voz: el servicio no devolvió audio.")
    except Exception as e:
        raise HTTPException(503, f"No se pudo generar la voz. Revisa la conexión a internet. ({e})")

    async def cuerpo():
        try:
            yield primero
            async for trozo in trozos:
                yield trozo
        finally:
            await trozos.aclose()  # si el navegador corta (pausa, otro mensaje), se libera la conexión con el servicio

    return StreamingResponse(cuerpo(), media_type="audio/mpeg", headers=cabeceras)


@app.get("/api/sessions/{session_id}/tts")
async def sintetizar_audio_get(session_id: str, texto: str = ""):
    return await _audio_paciente(session_id, texto)


@app.post("/api/sessions/{session_id}/tts")
async def sintetizar_audio(session_id: str, body: dict):
    texto = body.get("texto", "")
    if not isinstance(texto, str):
        raise HTTPException(422, "El texto debe ser una cadena.")
    return await _audio_paciente(session_id, texto)


@app.post("/api/sessions/{session_id}/explicar")
async def explicar_decision(session_id: str, body: ExplicarIn):
    """«¿Por qué?» de una decisión (prueba, medicamento, indicación, disposición). Solo tras /finish."""
    s = _get_session(session_id)
    if not s.finished or s.modo == "urgencias":
        raise HTTPException(409, "Las explicaciones están disponibles al terminar la consulta.")
    if s.examen and await run_in_threadpool(asignaciones.sigue_abierta, s.asignacion_id):
        raise HTTPException(409, "Las explicaciones de un examen se publican cuando cierra el plazo.")
    if body.tipo not in explicar.TIPOS:
        raise HTTPException(422, "Tipo de decisión no válido.")
    res = await explicar.explicar(s, s.caso, body.tipo, body.id)
    if res is None:
        raise HTTPException(404, "No encontré esa decisión.")
    return res


@app.post("/api/sessions/{session_id}/finish")
async def terminar(session_id: str, body: FinishIn):
    s = _get_session(session_id)
    if s.modo == "urgencias":
        # La evaluación completa revelaría el diagnóstico y las señales de alarma: en urgencias se usa /triaje.
        raise HTTPException(404, "Esta sesión es de urgencias: usa el triaje para terminar.")
    if s.result:
        return _salida_finish(s)
    if s.busy:
        raise HTTPException(409, "El paciente aún está respondiendo.")

    req_diferenciales = s.nivel.get("diferenciales_requeridos", 0)
    difs = body.diferenciales or []
    if req_diferenciales > 0:
        if len(difs) != req_diferenciales:
            raise HTTPException(422, f"Debes ingresar exactamente {req_diferenciales} diagnósticos diferenciales.")
        difs_limpios = [d.strip() for d in difs if d and d.strip()]
        if len(difs_limpios) != req_diferenciales:
            raise HTTPException(422, "Los diagnósticos diferenciales no pueden estar vacíos.")
        if len(set(d.lower() for d in difs_limpios)) != req_diferenciales:
            raise HTTPException(422, "Los diagnósticos diferenciales no pueden repetirse.")

        dx_ppal_norm = evaluate.norm(body.diagnostico_estudiante)
        if any(evaluate.norm(d) == dx_ppal_norm for d in difs_limpios):
            raise HTTPException(422, "Un diagnóstico diferencial no puede ser idéntico al diagnóstico principal.")

    # Plan de tratamiento: obligatorio solo si el módulo está activo; si no, se ignora.
    plan = None
    if s.modulos_activos.get("plan"):
        try:
            plan = seguimiento.validar_plan(body.plan.model_dump() if body.plan else None)
        except seguimiento.SeguimientoError as e:
            raise HTTPException(e.status, e.mensaje)

    s.lock()
    try:
        s.result = await evaluate.evaluar(s, body.diagnostico_estudiante.strip(), body.diferenciales, plan)
        s.finished = True
    finally:
        s.unlock()
    sessions.guardar(s)
    consultas.registrar(s, s.result, body.diagnostico_estudiante.strip())
    return _salida_finish(s)
