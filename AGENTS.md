# AGENTS.md — Paciente Virtual

Instrucciones permanentes para Codex. Lee este archivo completo antes de tocar código. La tarea concreta de cada sesión está en `PROMPT_CODEX.md`.

## 1. Qué es

Simulador de pacientes para estudiantes de medicina (hackathon, equipo de 2).
El estudiante entrevista por chat a un **paciente virtual salvadoreño** y al final recibe una evaluación con el diagnóstico real.

- Las personas salen de **nvidia/Nemotron-Personas-El-Salvador** (Hugging Face, CC BY 4.0).
- Los casos clínicos son **ficticios** (`data/casos.json`).
- El LLM corre **local y gratis** con Ollama (`qwen2.5:7b`, ~22 tok/s en la RTX 4050 de 6 GB). Sin APIs de pago.
- Todo el texto de la app y de los prompts va **en español**.
- Aviso obligatorio visible en la UI: *"Casos ficticios, solo para práctica educativa. No sustituye consejo ni diagnóstico médico."*

## 2. Estado actual

**Hecho y verificado:**
- Flujo completo Nuevo paciente → chat en streaming → "Ver paciente" → diagnóstico → evaluación; 150 personas generadas.
- 8 casos clínicos con contexto salvadoreño validados por `scripts/validate_casos.py` (pendientes de revisión médica por profesional).

**Pendiente:**
- Fase 2: RAG con Chroma en Docker para citar guías clínicas en la evaluación.
- Pruebas automáticas (pytest) y pulido.
- Revisión médica de los casos (la hace una persona, no Codex).

## 3. Arquitectura

```
React (Vite) :5173 ──/api (proxy)──► FastAPI :8000 ──► Ollama (HOST) :11434
                                         │
                                         └─(fase 2)──► Chroma (Docker) :8001
```

- **El diagnóstico nunca sale al cliente hasta `/finish`.** Casos y sesiones viven en el backend (memoria).
- **Solo el backend habla con el modelo** (Ollama o una API, ver §21). Vite hace proxy de `/api` a `:8000`, no hay CORS que configurar en desarrollo.
- **Ollama corre en el host**, no en Docker (usa la GPU). Un contenedor lo alcanza en `http://host.docker.internal:11434`; si no conecta, arrancar Ollama con `OLLAMA_HOST=0.0.0.0`.
- **RAG nunca alimenta al paciente** (filtraría el diagnóstico). Solo se usa en la evaluación/feedback.
- **La app debe funcionar sin Docker ni RAG.** Si Chroma cae, se degrada sin citas.

## 4. Estructura real del repo

```
ai_in_action/
├─ AGENTS.md · PROMPT_CODEX.md · .env.example · .gitignore
├─ data/
│  ├─ personas.json            # generado por scripts/build_personas.py (150 adultos)
│  ├─ casos.json               # 3 casos hoy; meta: 8
│  └─ guias/                   # (fase 2) documentos para RAG
├─ scripts/
│  └─ build_personas.py        # dataset HF (streaming) -> personas.json
├─ backend/
│  ├─ requirements.txt
│  └─ app/
│     ├─ main.py               # rutas FastAPI + SSE
│     ├─ config.py             # env (.env en la raíz) y constantes
│     ├─ models.py             # ChatIn, FinishIn
│     ├─ sessions.py           # sesiones en memoria, lock con timeout
│     ├─ assign.py             # sorteo caso + persona compatible
│     ├─ prompts.py            # prompt del paciente y del feedback
│     ├─ llm.py                # cliente Ollama (stream_chat, chat_once, health)
│     └─ evaluate.py           # keywords + diagnóstico + feedback
└─ frontend/                   # Vite + React
   └─ src/ api.js · App.jsx · styles.css · components/{Chat,PatientCard,Results,Disclaimer}.jsx
```

El entorno virtual de Python está en `.venv/` (raíz). Python 3.13, Node 26.

## 5. Contratos de datos

### `data/personas.json` (generado; no editar a mano)
Campos reales: `id, nombre, edad, sexo ("F"|"M"), ocupacion, departamento, municipio, area, nivel_educativo, estado_civil, uuid, hogar, estilo` (`uuid` y `hogar` se añaden desde el dataset con `scripts/enriquecer_personas.py`).
El dataset **no trae nombre**: el primer nombre se extrae del texto de las columnas `*_persona`. `ocupacion` es una rama de actividad (p. ej. "Cultivo de hortalizas y melones…"), no un cargo.

### `data/casos.json` (lista de casos)
Campos obligatorios por caso:

| Campo | Contenido |
|---|---|
| `id` | `c_<tema>_NN` |
| `motivo_consulta` | frase del paciente, sin nombrar la enfermedad |
| `sintomas`, `antecedentes`, `habitos` | listas de texto en lenguaje llano |
| `datos_si_pregunta` | `{ tema: respuesta }`; solo se revelan si el estudiante pregunta |
| `restricciones` | `sexo[]`, `edad_min`, `edad_max`; opcionales `departamentos_tipicos[]`, `ocupaciones_tipicas[]` (prefijos en minúscula que se buscan en `ocupacion`) |
| `diagnostico` | nombre oficial |
| `diagnostico_alias` | variantes aceptadas (se comparan por palabra completa) |
| `lista_verificacion` | `[{id, texto, keywords[]}]`, `texto` en forma neutral ("Duración de la fiebre") |
| `banderas_rojas` | `[{id, texto, keywords[]}]`, señales de alarma |

Reglas de los casos: clínicamente simples y correctos; **nunca** poner el nombre del diagnóstico en `motivo_consulta`, `sintomas`, `antecedentes`, `habitos` ni `datos_si_pregunta`; keywords sin tildes ni mayúsculas, se comparan como **prefijo de palabra** (`"viaj"` detecta "viajó"); cuidado con prefijos que coinciden con palabras no relacionadas.

### API

| Método | Ruta | Cuerpo | Respuesta |
|---|---|---|---|
| GET | `/api/health` | — | `{ok, ollama, modelo, modelo_disponible, personas, casos, datos}` (+ `rag` en fase 2) |
| POST | `/api/sessions` | — | `{session_id, paciente:{nombre,edad,sexo,ocupacion,departamento,municipio,estado_civil,nivel_educativo,hogar,avatar_url}, motivo_consulta}` |
| POST | `/api/sessions/{id}/chat` | `{message}` | SSE: `data: {"token": "…"}`, `data: {"done": true}` o `event: error` |
| POST | `/api/sessions/{id}/finish` | `{diagnostico_estudiante}` | `{diagnostico_real, diagnostico_correcto, puntaje, cumplidos[], faltantes[], banderas[{id,texto,cumplida}], feedback, citas[{fuente,fragmento}]}` |

Códigos: 404 sesión inexistente, 409 sesión ocupada o terminada, 422 mensaje vacío, 503 faltan datos.
**Nunca** devolver `diagnostico`, `lista_verificacion`, `datos_si_pregunta` ni `banderas_rojas` antes de `/finish`.

### Puntaje
`puntaje = round(60 × fracción_checklist + 30 × diagnóstico_correcto + 10 × fracción_banderas)`.

## 6. Prompt del paciente (`prompts.py`)

Recibe la persona y lo que el paciente sabe de sí mismo; **jamás** el diagnóstico ni la lista de verificación. Reglas ya validadas que no se deben aflojar: motivo primero y síntomas poco a poco, 2-4 frases cortas con algo de emoción y muletillas propias de cada persona (sin inventar síntomas), sin términos médicos ni nombres de enfermedades, sin placeholders, no salir del personaje. Parámetros: `temperature 0.7`, `num_predict 180`, `num_ctx` desde `NUM_CTX` (2048 por defecto), últimos 12 mensajes de historial (peor caso medido: prompt con síntoma del turno, 12 mensajes largos y 180 tokens de respuesta ≈1920 de 2048; una consulta normal usa ≈1100).

## 7. RAG con Docker (fase 2)

Propósito: que el feedback cite guías clínicas reales. No toca el prompt del paciente.

- `docker-compose.yml` con servicio `chroma` (`chromadb/chroma`, puerto host 8001, volumen persistente). El backend sigue corriendo fuera de Docker en desarrollo.
- `scripts/ingest_guias.py`: lee `data/guias/*.md|*.txt|*.pdf`, parte en chunks (~500-800 tokens, solape ~80), embeddings con Ollama `bge-m3`, guarda en la colección `guias` con metadatos `{fuente, enfermedad, pagina}`. El nombre del archivo (sin extensión) es el `guia_ref` del caso.
- `backend/app/rag.py`: consulta top-k (3-4) filtrando por `enfermedad == caso["guia_ref"]`; devuelve `[{fuente, fragmento}]`.
- `evaluate.py`: con `RAG_ENABLED=true` pasa los fragmentos al prompt del feedback y rellena `citas`. Si Chroma o el embedding fallan, **continúa sin citas** y `/api/health` reporta `rag: false`.
- Solo documentos públicos o de licencia abierta (MINSAL, OPS/OMS). **No inventar contenido de guías ni copiar material con derechos.** Si no hay documentos, el ingest termina con mensaje claro, no con error.

## 8. Comandos

```powershell
# Ejecución completa (todo en uno)
.\iniciar.bat

# Backend (desde la raíz)
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000 --reload

# Frontend
cd frontend; npm install; npm run dev          # http://localhost:5173

# Datos
.\.venv\Scripts\python.exe scripts\build_personas.py 150

# Modelo (Ollama ya instalado)
ollama pull qwen2.5:7b
ollama pull bge-m3                              # solo fase 2

# Fase 2
docker compose up -d chroma
.\.venv\Scripts\python.exe scripts\ingest_guias.py
```

Variables en `.env` (ver `.env.example`): `OLLAMA_URL, LLM_MODEL, EMBED_MODEL, CHROMA_URL, RAG_ENABLED, NUM_CTX`.

## 9. Reglas para Codex

- Cambios pequeños y verificables; ejecuta lo que escribes (backend, tests, build del frontend) y reporta qué probaste y qué no.
- No cambies el contrato de la API ni el esquema de `casos.json` sin actualizar este archivo en el mismo cambio.
- No expongas campos ocultos antes de `/finish`. Hay (o debe haber) una prueba que lo verifique.
- No aflojes las reglas del prompt del paciente.
- Maneja errores explícitamente (Ollama caído, Chroma caído, archivo faltante) con mensajes claros; no los silencies.
- Estado compartido: las sesiones son por `session_id`; sin variables globales mutables para el chat.
- Sin secretos en el código; todo por `.env`. No toques `.env` real ni `data/personas.json` a mano.
- No añadas dependencias ni servicios fuera de este documento sin justificarlo en el resumen final.
- Texto de interfaz y prompts en español.
- Al terminar, no hagas commit salvo que se pida; el repo aún no usa git.

## 10. Definición de terminado

**Casos:** 8 casos que pasan el validador, con al menos 4 de contexto salvadoreño, ninguno nombra su diagnóstico fuera de `diagnostico`/`alias`.
**Tests:** `pytest` pasa; incluye prueba de que `/api/sessions` y `/chat` no exponen campos ocultos.
**RAG (si se hace):** con Chroma arriba y al menos 1 documento ingerido, `/finish` devuelve `citas`; con Chroma caído, devuelve lo mismo sin `citas` y sin error.
**UI:** el flujo completo sigue funcionando y el aviso de casos ficticios sigue visible.

## 11. Pruebas, plan y control (SEGUIMIENTO.md)

- Los módulos solo se activan si el caso tiene `revision_clinica.estado == "validado"` **con** `revisado_por`, `fecha` y `fuente` reales, o si el servidor corre con `SEGUIMIENTO_DEMO=true` (aviso visible de contenido sin validar).
- **Nunca marques un caso como `validado` ni inventes un revisor, una fecha o una fuente.** Todo el contenido clínico de pruebas, plan y evolución está hoy en `pendiente`: lo redactó una IA y nadie lo ha revisado. Solo una persona del área de la salud puede cambiar ese estado.
- El modelo no genera resultados de pruebas, medicamentos, dosis ni evolución: todo sale de `data/casos.json`, `data/catalogo_pruebas.json` y `data/formulario.json`. El modelo solo redacta la retroalimentación sobre listas ya calculadas.
- `niveles.json` tiene `pesos` (con módulos) y `pesos_sin_modulos` (clásicos). Los dos deben sumar 100.
- Endpoints nuevos: `GET /api/catalogo/pruebas`, `GET /api/catalogo/formulario`, `GET|POST /api/sessions/{id}/pruebas`; `POST /api/sessions/{id}/finish` acepta `plan`. Nada de `pertinencia`, `plan_esperado` ni `evolucion` sale al cliente antes de `/finish`.

## 12. Sesiones en disco

- Las sesiones viven en memoria **y** se guardan en `.sesiones/<id>.json` (`backend/app/sessions.py`), de modo que sobreviven a un reinicio del servidor. `sessions.get()` recupera del disco las que no están en memoria.
- Solo se guardan referencias (`caso_id`, `persona_id`) y el estado de la consulta; no se copia el contenido del caso. Guardar es de mejor esfuerzo: un fallo de escritura no rompe la petición.
- **Todo cambio de una sesión debe llamar a `sessions.guardar(s)`** (hoy: crear, chat, pista, pruebas, finish). Si añades un endpoint que modifica la sesión, guárdala también.
- Una pregunta sin respuesta (el reinicio interrumpió la petición) se descarta al restaurar.
- El sorteo normal reduce repeticiones excluyendo los dos casos más recientes del nivel cuando hay alternativas compatibles; si no quedan alternativas, conserva el sorteo normal. Un `caso_id` solicitado explícitamente siempre se respeta.
- Las pruebas usan una carpeta temporal (`conftest.py`); no escribas en `.sesiones/` desde los tests.
- `iniciar.bat` no usa `--reload`; `iniciar-dev.bat` sí (solo `backend/`).


## 13. Detección de preguntas

- `evaluate._hit(keywords, texto_normalizado)` es la **única** lógica de detección (guía de anamnesis, evaluación final y pistas). Compara por inicio de palabra, por raíz (sufijos, raíz ≥ 4 letras) y con contracciones `del→de`, `al→a`; claves de varias palabras deben coincidir consecutivas.
- `data/preguntas_ejemplo.json` es el banco de preguntas realistas (guía y los 8 casos), con `desarrollo` (para ajustar claves) y `reserva` (solo para medir, no copiar a las claves).
- Medir: `.\.venv\Scripts\python.exe scripts\medir_deteccion.py`. Umbrales (también en `backend/tests/test_deteccion.py`): desarrollo ≥ 95 %, reserva ≥ 80 %, cruces falsos ≤ 5 % por entidad.
- Al añadir o recortar claves: no incluir el diagnóstico ni sus alias, no usar palabras genéricas sueltas (`dolor`, `pecho`, `agua`…) si suben los cruces, y anotar en `CLAVES_RECORTADAS` (del test) las que se quiten.
- **Diagnóstico del estudiante** (`evaluate._diagnostico_correcto`): se evalúa por cláusulas (coma, punto y coma, punto, salto de línea). Un alias precedido por una negación en sus 4 palabras anteriores («no creo que sea dengue», «descarto dengue») no cuenta, y una respuesta que nombra más de 2 diagnósticos distintos de `casos.json` no cuenta como acierto. Es una heurística: no entiende paráfrasis. La lista de verificación sigue siendo por palabras clave (un mensaje con todas las claves las cumple).


## 13b. Habla del paciente

- Respuestas de 2-4 frases con reacción emocional breve; el primer mensaje es solo el motivo, en una frase. Cada persona tiene 3 **muletillas** estables (`habla.muletillas_para_persona`, semilla = id de la persona) que el prompt pide usar en menos de la mitad de las respuestas: sin esa instrucción el 7B las pegaba al final de todas. Cada muletilla lleva su uso entre paréntesis cuando se presta a mal uso («ni modo» = resignación ante algo inevitable). Dosificación: `system_paciente(..., turno)` (turno = respuestas previas del paciente, calculado en `mensajes_paciente`) separa el síntoma principal de «otros síntomas» (solo se confirman si preguntan por ellos) e indica **un único síntoma nuevo por turno** para las preguntas generales («¿algo más?»), empezando por los que el motivo no menciona. Una regla genérica de «poco a poco» no bastaba con el 7B. Medido en HTA: de 4+ síntomas por respuesta a 1-3; no es determinista. No uses esto con urgencias (allí los signos se muestran sin que los pidan). También exige **no repetir las palabras de la pregunta** (contestar directo). Son un borrador sin validar por hablantes nativos, igual que `data/habla_salvadorena.json`.
- **«j» de la aspiración:** en pantalla solo desde el nivel 2 (en el 1 dificulta la lectura; configurable con `texto_aspirado` en el nivel). La **voz** (TTS) siempre pronuncia con «j»: el `done` del chat trae `texto_voz` (aspirado) y el frontend lo guarda en `voz`. `texto_original` (sin «j») sigue en el `done`; el historial del modelo guarda el texto sin «j».
- Si añades reglas al prompt, mantén `MAX_CHARS_PROMPT` en `test_prompt_habla.py` (peor caso ≈1320 tokens de 2048).

## 14. «¿Por qué?» (explicaciones)

- `POST /api/sessions/{id}/explicar` con `{tipo: "prueba"|"medicamento"|"indicacion"|"disposicion", id}`. Solo tras `/finish` (409 antes). Devuelve `{tipo, id, titulo, valoracion, nota, explicacion, fuentes[{fuente,fragmento}], origen: "guia"|"ia"|"caso", modelo_no_disponible}`.
- Lógica en `backend/app/explicar.py`, en dos niveles:
  1. **Con guía** (`origen: "guia"`): si `RAG_ENABLED=true` y hay fragmentos relevantes, el modelo redacta **solo** a partir de ellos y cita `[n]`. Búsqueda híbrida: primero los fragmentos con términos propios de la decisión (hasta `RAG_MAX_DISTANCIA_LEXICA`, 780) y luego los cercanos (≤ `RAG_MAX_DISTANCIA`, 660; distancia L2 de Chroma con `bge-m3`, relevantes ~480-640, ajenos >700). Se descartan fragmentos de bibliografía y el prompt no incluye la nota del caso (el modelo no debe presentarla como cita).
  2. **Sin guía** (`origen: "ia"`): si el RAG está apagado, no hay fragmentos o el modelo responde `SIN_SUSTENTO`, el modelo **razona de forma general** (para qué sirve, por qué encaja con el diagnóstico según la valoración, alternativa o precaución). El prompt le prohíbe dosis y contradicciones y le pide ampliar, no repetir, la nota del caso; el nombre llega sin dosis (`sin_dosis`: «Enalapril 20 mg» → «Enalapril»). Es lo que hace útil el botón sin necesidad de guías: **no vuelvas a devolver solo la nota**, que el estudiante ya ve en la lista.
  3. `origen: "caso"` solo si el modelo no está disponible (`modelo_no_disponible: true`); la interfaz lo dice y ofrece reintentar.
- La explicación general sale del conocimiento del 7B, **sin validar**: se muestra siempre como «generada con IA como apoyo educativo, sin validar por un profesional». Medido con el 7B: razona bien el mecanismo y el porqué, pero puede ser impreciso en matices clínicos (p. ej. afirmar que conviene no medicar al inicio, o cómo actúa el reposo); no la presentes como recomendación médica.
- `/finish` añade ids opcionales (`pruebas.esenciales_faltantes_ids`, `plan.medicamentos_faltantes_ids`, `plan.indicaciones.faltantes_ids`) para pedir la explicación de lo que faltó.
- Los PDFs de `data/guias/` no se suben a git; fuentes y enlaces en `data/guias/README.md`. No inventes contenido de guías.
- **Rendimiento (6 GB de VRAM):** los embeddings de las consultas se piden con `num_gpu: 0` (`EMBED_EN_CPU=true`). Con `bge-m3` en la GPU, Ollama expulsaba a `qwen2.5:7b` y lo recargaba en la respuesta siguiente: cada par embedding+respuesta pasaba de ≈5 s a ≈17 s. No quites esa opción sin volver a medirlo (`ollama ps` debe mostrar ambos modelos cargados).
- Interfaz: `frontend/src/components/PorQue.jsx` (botón «¿Por qué?» en `Results.jsx`; «Pensando…» mientras responde, ~6-9 s con el 7B).

## 15. Modo urgencias (borrador)

- Datos en `data/urgencias.json` (5 casos: 3 rojos, 1 amarillo, 1 verde); misma estructura conversacional que `casos.json` más `caso_base`, `urgencia` y `revision_clinica`. Validación: `scripts/validate_urgencias.py` (estructura, ids de signos, alias del diagnóstico fuera de lo que dice el paciente, los tres niveles presentes).
- Lógica en `backend/app/urgencias.py` (carga, límites, datos públicos y `calcular_triaje`); `main.py` solo enruta. **No metas lógica de urgencias en `main.py`.** Cuidado con los imports locales: un `import json` dentro de una función hace local ese nombre en toda la función (rompió `sessions._cargar` una vez).
- Todo caso de urgencias debe permanecer `revision_clinica.estado: "pendiente"` hasta revisión real por personal de salud. El modo solo se ofrece con `SEGUIMIENTO_DEMO=true` o con casos `validado`; `GET /api/health` reporta `urgencias: true|false` y la interfaz oculta el modo si es `false`. Muestra aviso de contenido no validado.
- `POST /api/sessions` acepta `modo: "consulta"|"urgencias"`. En urgencias solo expone `tiempo_limite_seg`, `max_preguntas`, `preguntas_minimas_semaforo` y `acompanante: {relacion}`; nunca prioridad correcta, signos, acción ni explicación antes del triaje. `caso_id` inexistente → 404.
- `POST /api/sessions/{id}/triaje` acepta `{prioridad, accion}` (409 con menos preguntas de las mínimas o si ya se envió, 422 valores inválidos). Devuelve prioridad/acción correctas y elegidas, signos y preguntas esenciales como **texto**, `puntaje`, `desglose`, `aprobado`, `alerta_seguridad`, `explicacion`. El reloj y los límites (8 preguntas, 180 s, 2 pistas) se aplican en el servidor.
- Puntaje: prioridad 50 (exacta) / 25 (más urgente de lo necesario) / 0 (menos urgente); signos 30 (un caso sin signos activos, como el verde, los otorga completos); esenciales 10; rapidez 10; −5 por pista (máx. 2). Prioridad o acción menos urgente que la esperada → `alerta_seguridad` y `aprobado: false`. El modelo no decide nada de esto.
- El prompt de urgencias **se añade** al del paciente (`prompts.system_paciente`); no aflojes las reglas de `AGENTS.md` §6. Medido con `qwen2.5:7b` (30 respuestas): 0 fugas de la enfermedad o la prioridad, 1 respuesta de 13 palabras; el acompañante casi nunca responde por el paciente.
- Interfaz: `frontend/src/components/UrgenciasPanel.jsx` (cronómetro, chat, semáforo, acción, resultado). **No ofrece pistas**: ningún caso de `urgencias.json` tiene `pistas`, así que el botón no hacía nada; el servidor conserva el límite de 2 y el −5 por si se escriben pistas revisadas. Si las añades, vuelve a pasar `onPedirPista` al `Chat` y corrige el texto «−0,5 pts» del botón, que es el de consulta.
- En una sesión de urgencias, `/finish` responde 404 (devolvería el diagnóstico y las señales de alarma antes del triaje) y `/explicar` responde 409. Hay pruebas en `test_urgencias.py`.
- Aviso obligatorio en todas las pantallas: «Esto es una práctica con casos ficticios. En una emergencia real, llama a los servicios de emergencia de tu país.»
- Estas decisiones clínicas son borradores generados y no deben presentarse como recomendación médica. La activación real requiere revisión profesional completa.

## 16. Introducción (escena pixel art + diapositivas)

- Código en `frontend/src/intro/`: `Intro.jsx` (línea de tiempo), `Escena.jsx` (SVG de 160×90 «píxeles»), `PixelArt.jsx` + `sprites.js` (sprites descritos como texto: un carácter = un píxel), `Diapositivas.jsx` (portada + contenido), `musica.js` (música sintetizada con Web Audio: **sin archivos de audio ni derechos de autor**) e `intro.css`.
- Flujo: pantalla de inicio («Comenzar con música» / «Sin sonido» / «Saltar introducción», porque los navegadores no permiten sonar sin un clic) → escena nocturna (el estudiante lee, preocupado) → encuentra la app en su computadora → destello → dos diapositivas → la app.
- Se muestra al abrir la app una vez por sesión del navegador (`sessionStorage.pv_intro_vista`). `?intro=1` la fuerza, `?intro=0` la omite y el botón «Intro» de la cabecera la repite. Con `prefers-reduced-motion` salta directo a las diapositivas, sin animación.
- El silencio se recuerda en `localStorage.pv_intro_silencio`. Las dimensiones usan unidades de contenedor (`cqw/cqh`) para no depender de `vw`.
- Las diapositivas solo afirman lo que es cierto (modelo local con Ollama, 8 casos ficticios, contenido clínico sin validar). **Si cambias el producto, revisa el texto de `Diapositivas.jsx`.** La voz de los pacientes usa un servicio en internet (edge-tts), así que no digas «todo funciona sin conexión».

## 17. Retroalimentación generada

- `backend/app/texto.py` limpia Markdown, limita la longitud y evita cortar a media frase; `evaluate.py` reintenta una salida desviada y cae al feedback determinista si persiste.
- Las citas RAG siguen en la respuesta de `/finish`, pero no se incluyen en el prompt de retroalimentación: las guías se reservan para «¿Por qué?» para evitar que el feedback resuma capítulos en vez de describir el desempeño calculado.

## 18. Personajes ilustrados

- `PacienteAnimado.jsx` dibuja al paciente en 3 capas (base, ojos, boca) tomadas de `frontend/public/pacientes/capas/paciente_NN/`, con parpadeo y boca sincronizada con el audio (Web Audio `AnalyserNode`; `Chat.jsx` emite `pv-audio-play` / `pv-audio-stop` y guarda `window.__pvCurrentAudio`). Hay 10 personajes, elegidos por sexo y edad. Detalle en `ANIMACIONES.md` §5.
- **Movimiento solo en las capas, nunca en el marco** (`.paciente-stage`) y sin temblor ni resplandor rojo con el dolor. Precarga las 9 imágenes de cada personaje. Respaldos: imagen consolidada y luego iniciales.
- No dupliques las imágenes en otras carpetas (ya se quitaron ~44 MB de copias idénticas) ni subas archivos de trabajo (`scratch/` está en `.gitignore`). `avatar_url` (DiceBear) sigue en la API pero la interfaz ya no lo usa.

## 19. Perfil social de las personas

- Cada persona de `data/personas.json` puede tener `perfil: {vive_con, dieta, actividad_fisica, trabajo}` y `perfil_version: 1`. Los valores son resúmenes del dataset; `null` significa que no había un dato utilizable. No edites `personas.json` a mano.
- Para reconstruir personas y perfiles: `scripts/build_personas.py 150` → `scripts/extraer_fuente_personas.py` → `scripts/generar_perfiles.py`. El archivo intermedio `data/personas_fuente.json` está en `.gitignore`; no se necesita para usar la app con el `personas.json` del repositorio.
- `scripts/generar_perfiles.py` usa Ollama (`qwen2.5:7b`), es reanudable y valida anclaje al texto, términos médicos, Markdown y límites de palabras. Revisa su muestra aleatoria de 15 personas y fuentes antes de integrar perfiles nuevos.
- `prompts._bloque_perfil_social` solo añade el campo social preguntado, en modo consulta, y solo cuando `habitos`, `antecedentes` o `datos_si_pregunta` no cubren ese tema. Si la pregunta es clínica, no envíes el perfil en ese turno. La instrucción para la pregunta social actual va junto al último mensaje para mantenerla breve y clara. Si el caso describe el trabajo (por ejemplo, reparto y transporte), el caso manda y no se contradice con el perfil. En urgencias el bloque no se usa.
- El bloque debe mantenerse en ≤350 caracteres y `MAX_CHARS_PROMPT` no se aumenta sin medir el peor caso con Ollama. El perfil no se devuelve en `POST /api/sessions` ni en ningún otro endpoint previo a `/finish`.
- Pruebas: validación de los perfiles de las 150 personas, temas cubiertos por el caso, omisión en urgencias, no fuga de campos ocultos y presupuesto del prompt. El perfil social es ficticio/sintético y no es información clínica.

## 20. Peso, estatura y signos vitales

- **Peso y estatura son de la persona.** El dataset no trae datos del cuerpo: `scripts/generar_antropometria.py` añade a `personas.json` `peso_kg`, `estatura_cm`, `imc` y `antropometria_version`, de forma determinista por id y sin modelo (lógica en `backend/app/signos.py`). Las medias (≈166 cm hombres, ≈153 cm mujeres; IMC medio por edad) son **aproximadas y están por confirmar con una fuente citable**; no las presentes como datos de población. Un caso puede fijar `antropometria: {"imc": [min, max]}` (hoy DM2 y crisis hipertensiva): el peso se ajusta al rango y la estatura no cambia.
- **Los signos vitales son del caso.** `signos_vitales` en `casos.json` y `urgencias.json` trae un rango `[min, max]` por signo (`temperatura_c`, `pa_sistolica`, `pa_diastolica`, `fc_lpm`, `fr_rpm`, `spo2_pct`); cada sesión toma un valor dentro del rango, con semilla = id de sesión (repetir la toma da lo mismo). `scripts/agregar_signos_vitales.py` los escribe; **son un borrador sin revisión clínica** (los redactó una IA) y siguen la misma regla que pruebas y plan: solo se ofrecen con un caso `validado` (con `revisado_por`) o con `SEGUIMIENTO_DEMO=true` (`signos.activo`). No los marques como validados.
- **Qué sale y cuándo.** `POST /api/sessions` (consulta y urgencias) devuelve `paciente.antropometria` `{peso_kg, peso_lb, estatura_cm, estatura_m, imc}` y `signos_vitales: bool` (si se ofrece el botón), **nunca los valores**. `POST /api/sessions/{id}/signos` devuelve `{temperatura_c, pa_sistolica, pa_diastolica, pa, fc_lpm, fr_rpm, spo2_pct}` (404 si el caso no los ofrece, 409 con la consulta terminada) y marca `signos_tomados` en la sesión (se guarda en disco). `/finish` añade `examen_fisico: {signos_vitales_tomados}` o `null`: es informativo y **no puntúa** (los pesos de los niveles siguen sumando 100).
- **El modelo no dice signos vitales.** Peso y estatura entran al prompt solo si la pregunta los menciona (`prompts._instruccion_cuerpo`, en libras y metros, <260 caracteres, junto a la última pregunta como el perfil social); los signos vitales no entran nunca (hay prueba). Si cambias esa instrucción, mide el peor caso de `MAX_CHARS_PROMPT`.
- Interfaz: `SignosVitales.jsx` (botón «Tomar signos vitales» en `PatientCard`; los valores aparecen al pulsarlo) y peso, estatura e IMC en «Ver datos personales». `validate_casos.py` y `validate_urgencias.py` revisan los rangos (`signos.errores_rangos`: plausibles, mínimo ≤ máximo, presión de pulso). Pruebas en `backend/tests/test_signos.py`.

## 21. Proveedor del modelo (Ollama o API)

- `backend/app/llm.py` tiene dos proveedores, elegidos con `LLM_PROVIDER`: `ollama` (por defecto, local) y `openai` (cualquier API con el formato de OpenAI: `/chat/completions` con SSE y `/models`; probado con un servidor simulado y con el `/v1` de Ollama, **no con Gemini real: no hay clave en el repo**). El resto de la app solo usa `stream_chat`, `chat_once`, `health`, `calentar` y `LLMError`; no importes `httpx` para hablar con el modelo en otro lado.
- Variables (solo `openai`): `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_EXTRA_BODY` (JSON; p. ej. `{"reasoning_effort": "none"}` para Gemini 2.5, cuyos modelos «piensan» y pueden gastar `max_tokens` sin devolver texto), `LLM_MAX_TOKENS_PARAM`, `LLM_TIMEOUT`, `LLM_REINTENTOS` (429 y 5xx, con espera y `Retry-After`). `LLM_MODEL` es el nombre en esa API.
- **La clave solo vive en el `.env` del servidor** (quien instala pone la suya): nunca en el código, ni en `/api/health`, ni en mensajes de error o logs, ni en el navegador. Hay pruebas que lo verifican; si añades mensajes de error, no incluyas cabeceras ni el cuerpo de la petición.
- Los mensajes se normalizan para las APIs (`_normalizar_mensajes`): un solo `system` al inicio, la instrucción del turno (perfil social, peso y estatura) pasa a encabezar el mensaje del usuario y se descartan assistant sueltos al principio. Ollama recibe los mensajes tal cual.
- `/api/health` añade `proveedor` y `llm` (`ollama` queda como alias, que la interfaz lee). Con una API consulta `/models` y lo recuerda 60 s; un 404/lista vacía se trata como «no comprobable» y se asume que el modelo existe. `calentar()` no llama a una API (cada petición cuesta). `iniciar.bat` omite Ollama con `LLM_PROVIDER=openai`.
- **El RAG no cambia**: sus embeddings siguen siendo `bge-m3` en Ollama (CPU). Cambiar el modelo de embeddings obliga a reindexar las guías. Sin Ollama, `RAG_ENABLED=false`.
- Los prompts están afinados con `qwen2.5:7b`. Antes de recomendar otro modelo, corre `scripts/auditar_habla.py` y revisa fugas del diagnóstico, largo de respuesta e idioma. Pruebas en `backend/tests/test_llm_proveedores.py`.

## 22. Voz del paciente (TTS)

- `backend/app/tts_service.py` usa **edge-tts** (voces es-SV Lorena y Rodrigo; tono y ritmo según la edad). Es un servicio no oficial de Microsoft, sin licencia comercial (ver el plan de producción antes de venderlo).
- **Streaming y caché.** `GET /api/sessions/{id}/tts` reenvía el MP3 a medida que Edge TTS lo produce (`stream_audio`): el primer trozo llega en ≈0,7-1,2 s en vez de esperar el archivo completo (≈2,4 s), y el `<audio>` del navegador empieza a sonar con él. El endpoint espera al primer trozo antes de responder, para poder dar 422/503 si el servicio falla. Un fallo **antes** del primer trozo se reintenta (3 intentos); uno a mitad de audio no, porque repetirlo duplicaría el inicio. Las 64 respuestas más recientes se guardan en memoria (`desde_cache`: mismo texto, voz y perfil): volver a escuchar un mensaje es instantáneo. Un audio cortado no se guarda. Hay pruebas en `test_tts.py` (sin llamar a Microsoft).
- **Texto que lee la voz.** El `done` del chat trae `texto_voz`, con la «j» de la aspiración (`habla.aspirar`: «pajtillaj», «ejtoy»). Una voz estándar lee esa «j» como la jota velar (/x/), no como la [h] salvadoreña, y las palabras respelladas pueden perder su identidad para el modelo de voz: **es la primera sospecha cuando «no entiende los salvadoreñismos»**. Compara con `python scripts/probar_voces.py` (hoja de escucha en `scratch/voces/index.html`, con la versión normal y la «con j» de cada frase y otras voces de Centroamérica). Con edge-tts no se puede dar fonemas (SSML); eso exige un proveedor oficial (Azure Speech u otro).

## 23. Cuentas y panel del docente

- **Apagado por defecto.** `AUTH_MODE=off` (por defecto): no hay cuentas, las rutas de cuentas responden 404 y la app es anónima como siempre (demo y uso local). `opcional`: se puede entrar o practicar como invitado (solo las consultas con cuenta se guardan para el docente). `obligatoria`: hay que entrar (`POST /api/sessions` da 401). Otras variables: `DB_PATH` (SQLite, por defecto `.datos/app.db`, en `.gitignore`), `ADMIN_EMAIL`, `SESION_AUTH_DIAS` (7), `COOKIE_SECURE` (`true` detrás de HTTPS).
- **Sin dependencias nuevas.** `backend/app/db.py` usa `sqlite3` (una conexión por operación; las rutas que la usan son `def`, no `async def`, para que FastAPI las ejecute en un hilo) y versiona el esquema con `PRAGMA user_version`. Tablas: `usuarios`, `accesos`, `invitaciones`, `grupos`, `miembros`, `consultas`. Para pasar a Postgres más adelante, el SQL es estándar y está en `db.py`, `auth.py`, `cuentas.py`, `docente.py` y `consultas.py`.
- **Seguridad** (`backend/app/auth.py`): contraseñas con scrypt y sal propia (8-128 caracteres); acceso por cookie `pv_sesion` HttpOnly + SameSite=Lax con un token aleatorio del que solo se guarda el SHA-256; límite de 5 intentos fallidos por correo+IP en 15 min (en memoria); mismo mensaje y tiempo parecido si el correo no existe; nunca se devuelve ni se registra la contraseña ni su hash. El CSRF se cubre con SameSite=Lax y cuerpos JSON (CORS solo para `CORS_ORIGINS`). **Detrás de un proxy inverso, `request.client.host` es el del proxy**: no confíes en el primer-admin automático; fija `ADMIN_EMAIL`.
- **Roles.** `estudiante` (por defecto), `docente`, `admin`. El administrador sale de `ADMIN_EMAIL`; sin esa variable, solo la primera cuenta creada desde la misma máquina. Los docentes y administradores nuevos se registran con un código de invitación de un solo uso (`POST /api/admin/invitaciones`, vale 7 días). Los estudiantes se unen a un grupo con su código de 6 caracteres (al registrarse o con `POST /api/grupos/unirse`).
- **Qué ve el docente.** Solo sus grupos (el admin ve todos; un grupo ajeno responde 404, no 403). De cada estudiante ve **resultados** (puntaje, preguntas y señales de alarma omitidas, diagnóstico que escribió, pistas, signos vitales tomados), **nunca la conversación** (no se guarda en la base). Solo cuentan las consultas terminadas **después** de que el estudiante se unió al grupo. Un estudiante en varios grupos aparece en todos. El estudiante puede borrar su cuenta y todos sus resultados (`DELETE /api/auth/cuenta`, con su contraseña).
- **Dónde se guarda.** `consultas.registrar(s, resultado)` se llama al final de `/finish` y de `/triaje` (de mejor esfuerzo, como `sessions.guardar`: un fallo de la base no rompe la evaluación). La sesión recuerda su `usuario_id` (también tras un reinicio). «Mi progreso» con cuenta sale de la base (§25).
- **API.** `GET /api/auth/yo`, `POST /api/auth/{registro,login,logout}`, `DELETE /api/auth/cuenta`, `POST /api/grupos/unirse`, `GET /api/{mis-grupos,mis-consultas}`, y del docente `GET|POST /api/docente/grupos`, `GET /api/docente/grupos/{id}[/estadisticas|/resultados|/resultados.csv]`, `POST …/archivar`, `DELETE …/estudiantes/{id}`, `POST /api/admin/invitaciones`. El CSV neutraliza fórmulas (`=`, `+`, `-`, `@` al inicio de una celda) y lleva BOM para Excel. `/api/health` añade `cuentas`.
- **Interfaz.** `Acceso.jsx` (entrar/crear cuenta), `MiCuenta.jsx` (grupos, historial, borrar cuenta), `PanelDocente.jsx` (grupos, resumen, estudiantes, resultados, CSV). Con `AUTH_MODE=off` no aparece nada de esto. Pruebas en `backend/tests/test_cuentas.py` (autorización entre docentes, límites, inyección, CSV, privacidad).
- **Pendiente (no hecho):** inicio de sesión institucional (SSO/LTI), 2FA. La recuperación de contraseña está en §29.


## 24. Asignaciones y examen

- **Requiere cuentas** (`AUTH_MODE` ≠ `off`); sin ellas las rutas responden 404. Esquema v2 en `db.py`: `asignaciones`, `intentos` y `consultas.asignacion_id`. Sin variables de entorno nuevas ni dependencias.
- Lógica en `backend/app/asignaciones.py` (rutas y reglas) y `plazos.py` (`ventana`: «proximamente»/«abierta»/«cerrada»; `resultado_oculto`). **No metas esa lógica en `main.py`.** Una asignación es de un grupo, con `caso_id` (o sorteo), `nivel`, `modo` (`practica`|`examen`), `abre_en`/`cierra_en`, `intentos_max`, `tiempo_limite_min` y `resultado_al_cierre`.
- **Reglas en el servidor, no en el cliente.** `POST /api/sessions` acepta `asignacion_id`: exige sesión iniciada (401), pertenecer al grupo y que la asignación no esté archivada (404 si no) y que esté abierta (409). El intento se **reserva de forma atómica** (`INSERT … SELECT … WHERE COUNT < intentos_max`), de modo que dos peticiones simultáneas no superan el máximo. Si ya hay un intento sin terminar, se **retoma** (mismo caso, historial) en vez de gastar otro.
- **Examen:** `reglas_examen` desactiva la guía de anamnesis y las pistas; `/explicar` responde 409 hasta que cierre el plazo; el chat responde 409 «Se acabó el tiempo…» pasado `limite_seg` (el diagnóstico y el plan se aceptan y se marcan `tiempo_agotado`). Al cerrar el plazo no se puede retomar un intento a medias.
- **Resultado diferido:** mientras el plazo está abierto, `/finish` devuelve `{enviado: true, titulo, mensaje}` (sin puntaje, diagnóstico ni lista de verificación), `mis-consultas` oculta puntaje y nombre del caso y `GET /api/mis-consultas/{id}` no da detalle. Al cerrar (por fecha o con `/cerrar`) se muestra todo. **No añadas campos del resultado a ninguna respuesta previa al cierre**; hay pruebas en `test_asignaciones.py`.
- Con varios intentos, la nota de la tarea es el **mejor** intento. Un estudiante en varios grupos aparece en todos; las consultas solo se atribuyen por `asignacion_id`.
- Rutas: `GET /api/mis-tareas`, `GET /api/docente/casos`, `GET|POST /api/docente/grupos/{gid}/asignaciones`, `GET|PATCH|DELETE /api/docente/asignaciones/{aid}`, `POST …/cerrar`, `GET …/resultados.csv` (columnas «Tarea» y «Fuera de tiempo»). Solo el docente del grupo (o el admin) las usa; las ajenas dan 404.
- Interfaz: `Tareas.jsx` (pestaña del panel docente), `MisTareas.jsx`, `BannerTarea.jsx` (tarea y cronómetro durante la consulta) y `Entrega.jsx` (pantalla «Entregado»).
- **Pendiente:** inicio de sesión institucional (SSO/LTI). Las tareas de urgencias están en §27, las notas en §28 y la contraseña en §29.


## 25. Progreso del estudiante en la cuenta

- **Con cuenta, el progreso sale del servidor** (`backend/app/progreso.py`): las consultas de práctica terminadas (`modo = 'consulta'` y sin `asignacion_id`; ni urgencias ni tareas) de la tabla `consultas`, las últimas 200. Así «Mi progreso» y los niveles desbloqueados siguen al estudiante entre equipos. Sin cuenta (o con `AUTH_MODE=off`) todo sigue en `localStorage` como antes.
- `GET /api/mi-progreso` → `{historial[], resumen, importadas}`. Cada registro tiene la misma forma que el progreso local (`fecha` ISO, `nivel`, `caso_id`, `diagnostico_real`, `puntaje`, `diagnostico_correcto`, `pistas_usadas`, `preguntas_usadas`, `pruebas_puntaje`, `plan_puntaje`, `alertas_seguridad`) más `id` e `importada`. `resumen` trae promedio, promedio de las últimas 5 y las 5 previas, y lo que más se omite (preguntas y señales de alarma). Es solo para quien lo pide: ve lo suyo, nunca lo de otro.
- **Importar el historial del navegador** (`POST /api/mi-progreso/importar`, hasta 200 registros): el cliente lo escribió, así que se guarda con `consultas.origen = 'importada'` (esquema v3). Cuenta para el progreso del propio estudiante, pero **el docente no lo ve**: `docente._filas_resultados` y el conteo de `listar_grupos` filtran `origen = 'servidor'`. Si añades otra consulta SQL para el docente, filtra igual. Se valida todo (caso existente, rangos, fecha no futura, máximo 200 importadas por estudiante) y repetirlo no duplica (el id sale de usuario+fecha+caso+puntaje).
- **No se puede reiniciar** el progreso de la cuenta desde la interfaz: son los mismos datos que ve el docente. Se borra con la cuenta (`DELETE /api/auth/cuenta`, cascada).
- Frontend: `progress.js` guarda en memoria lo que trae el servidor (`usarProgresoDeCuenta`) y las funciones de siempre (`cargarProgreso`, `estaNivelDesbloqueado`…) lo leen igual, de forma síncrona; `cargarProgresoLocal` es solo el del navegador. `App.jsx` sincroniza al cambiar el usuario y tras cada consulta terminada. `setModoDemo` es del navegador.
- **Vista del docente por estudiante:** `GET /api/docente/grupos/{gid}/estudiantes/{eid}` (resultados desde que se unió, tendencia, promedio por nivel, qué omite más; nunca la conversación). Un estudiante de otro grupo o un grupo ajeno responden 404. Interfaz: clic en el nombre en la pestaña «Estudiantes» (`DetalleEstudiante` en `PanelDocente.jsx`); `Barra.jsx` y `Tendencia.jsx` se comparten con «Mi progreso».
- Pruebas en `backend/tests/test_progreso.py`.
- **Pendiente:** mapa de habilidades por competencia (hoy solo se mide por ítems omitidos), progreso de urgencias, que el progreso desbloquee niveles también en el servidor (hoy el nivel se decide en el cliente).


## 26. Casos escritos por docentes

- **Requiere cuentas.** Esquema v4: tabla `casos_docente` (`id` = `x_<hex>`, `docente_id`, `datos` en JSON con el formulario ya limpio, `archivado`). Lógica en `backend/app/casos_docente.py`; no metas lógica de casos en `main.py`. Sin variables de entorno ni dependencias nuevas.
- **Un caso del docente tiene la misma forma que uno de `casos.json`** (`armar_caso`), así que el paciente, la evaluación y las pistas lo usan sin cambios. `assign.obtener_caso` lo resuelve por el prefijo `x_` (import local de `casos_docente`); es el único punto de entrada para restaurar sesiones, validar tareas y nombrar casos. Con `AUTH_MODE=off` un id `x_` no se resuelve. **No entra al sorteo aleatorio** (`sortear` sin `caso_id` usa solo `casos.json`).
- **Quién lo puede jugar.** Su autor y los administradores (`POST /api/sessions` con `caso_id` `x_…`; cualquier otro, o un invitado, recibe 404), y los estudiantes del grupo **desde una tarea** (`_iniciar_tarea` ya autoriza por pertenencia al grupo). Crear una tarea con un caso ajeno da 404 (`exigir_visible`). Los casos propios salen en `GET /api/docente/casos` con `propio: true`.
- **Sin módulos clínicos.** No lleva `pruebas`, `plan_esperado`, `evolucion` ni `signos_vitales` (el docente no los puede editar), así que `calcular_modulos_activos` y `signos.activo` los dejan apagados, incluso con `SEGUIMIENTO_DEMO=true`. `revision_clinica.estado` es `"docente"` (nunca `validado`: **no lo cambies**) y `POST /api/sessions` añade `origen: "docente"`; la interfaz muestra «Caso escrito por tu docente. No ha pasado por la revisión clínica de la plataforma».
- **Validación** (`casos_docente.validar`, mensajes en español, todo en el servidor): textos y cantidades, edad 18-100 con al menos 5 personas compatibles, y las reglas de `AGENTS.md` §5: el paciente nunca nombra su enfermedad (motivo, síntomas, antecedentes, hábitos y datos «si pregunta» se comparan con el diagnóstico y sus alias como palabra completa) y las claves no pueden ser el diagnóstico. Las claves se normalizan (minúsculas, sin tildes, sin repetidas), 1-25 por pregunta. Las **advertencias** no impiden guardar (sin alias, claves muy generales, menos de 5 preguntas, sin señales de alarma). Un 422 devuelve `detail: {mensaje, errores[]}`.
- **Pistas:** se generan de la lista de verificación (niveles 1-2 genéricos; el docente puede escribir una pista opcional por pregunta para los niveles 2 y 3).
- **Rutas** (`requerir_docente`; uno ajeno responde 404, el administrador ve todos): `GET|POST /api/docente/mis-casos`, `GET|PUT|DELETE /api/docente/mis-casos/{id}`, `POST …/{id}/archivar`, `POST …/validar` (sin guardar), `POST …/probar-deteccion` (qué preguntas esenciales activa una pregunta de ejemplo, con `evaluate._hit`), `POST …/desde/{caso_base}` (copia un caso de la biblioteca como borrador **sin guardar**, solo el contenido de la entrevista) y `GET /api/docente/biblioteca`. Máximo 100 casos por docente. No se elimina un caso usado por una tarea o con consultas hechas (409): se archiva, y las tareas que ya lo usan siguen funcionando.
- Editar un caso cambia lo que juegan los intentos **siguientes** (y una sesión restaurada tras un reinicio): lo ya evaluado no se recalcula. Interfaz: `CasosDocente.jsx` (pestaña «Mis casos» del panel docente: lista, copiar de la biblioteca, formulario con «Revisar», probador de claves y «Probar este caso»).
- Pruebas en `backend/tests/test_casos_docente.py` (autorización entre docentes, ningún campo oculto antes de `/finish`, módulos apagados, no entra al sorteo, copiar los 8 casos de la biblioteca da borradores válidos).
- **Pendiente:** compartir casos entre docentes, borradores incompletos (hoy solo se guarda un caso válido), módulos clínicos propios (pruebas, plan, evolución) con revisión, importar/exportar casos.


## 27. Tareas de urgencias

- Una tarea o examen puede tener un caso del modo urgencias (`caso_id` `u_…`; `asignaciones.es_de_urgencias`). Sin esquema, rutas ni variables nuevas: usa las asignaciones de §24. `GET /api/docente/casos` añade los casos de urgencias (con `tipo: "urgencias"` y `dificultad: null`) **solo si el modo está habilitado** en el servidor (`urgencias.disponible()`: casos validados o `SEGUIMIENTO_DEMO=true`), y `_publica` devuelve `tipo` (`urgencias` o `consulta`).
- **Qué se fija solo.** El nivel se guarda como 1 y no aplica. El reloj, el máximo de preguntas y la ausencia de pistas son los del caso (`urgencias.json`, §15) y los aplica el servidor desde que el estudiante empieza (`iniciada_en`); por eso una tarea de urgencias **no admite `tiempo_limite_min`** (422, también por `PATCH`). Sí valen `modo` (práctica o examen), plazos, intentos y `resultado_al_cierre`. Crear la tarea con el modo apagado da 422; si se apaga después, el estudiante recibe 403 al empezar y no se le gasta el intento (se libera).
- **Un solo camino para empezar.** `main._elegir_urgencias` (caso + persona compatible) y `main._payload_urgencias` los usan la práctica libre y `_iniciar_tarea`; no los dupliques. Lo que sale al cliente sigue siendo solo `urgencias.datos_publicos` (nada de prioridad, signos ni acción antes del triaje; hay prueba).
- **Retomar.** Si el estudiante recarga con un intento sin terminar, `_iniciar_tarea` devuelve la misma sesión (sin gastar intento) con `reanudada`, `mensajes` y `restante_seg` (lo que queda del reloj, calculado en el servidor: no se reinicia). Si ya pasó el tiempo, `restante_seg` es 0 y el chat da 409, pero puede enviar el triaje.
- **Entrega.** `POST /api/sessions/{id}/triaje` pasa por `_salida_finish`: con `resultado_al_cierre` y plazo abierto devuelve solo `{enviado, titulo, mensaje}` (`UrgenciasPanel` llama a `onEntregado` → pantalla «Entregado»); si no, el resultado completo. `consultas.registrar` ya guardaba el triaje con `asignacion_id`, así que «Mis tareas», el detalle y el CSV del docente funcionan igual (el diagnóstico correcto no aplica: `null`).
- Pruebas en `backend/tests/test_asignar_urgencias.py`.
- **Pendiente:** el panel del docente no muestra aún el detalle del triaje por estudiante más allá del puntaje y lo omitido.


## 28. Libro de notas y reportes

- **Requiere cuentas.** Esquema v5: `asignaciones.peso` (1-100, por defecto 1; se fija al crear y se cambia con `PATCH`; `_publica` lo devuelve). Lógica en `backend/app/notas.py`; es solo lectura sobre `asignaciones` y `consultas`, sin variables ni dependencias nuevas.
- **Reglas de la nota** (están también en la interfaz; si las cambias, cambia ambas): la nota de una tarea es el **mejor intento**; una tarea **cuenta** para la final de un estudiante si la entregó, o si ya cerró y estaba en el grupo cuando se creó (`asignaciones.creada_en >= miembros.unido_en`; entonces vale 0); una tarea abierta sin entregar, o creada antes de que se uniera, no cuenta. Final = promedio de las que cuentan ponderado por `peso`. No entran las prácticas libres. Las celdas tienen estado `entregada | sin_entregar | pendiente | no_aplica`.
- `GET /api/docente/grupos/{id}/notas?escala=100|10` devuelve `{grupo, escala, tareas[{id,titulo,modo,peso,estado,tipo,caso,entregaron,promedio}], estudiantes[{nombre,correo,celdas,final,contadas}], promedio_final}` y `GET …/notas.csv` lo mismo para hoja de cálculo (números, vacío cuando no cuenta, fila de promedios, BOM, fórmulas neutralizadas con `docente._celda`). Cualquier otra escala da 422. Solo el docente del grupo o el administrador (un grupo ajeno responde 404, un estudiante 403). El docente ve las notas aunque el resultado esté diferido para el estudiante.
- Interfaz: pestaña «Notas» del grupo (`Notas.jsx`: escala, CSV y «Imprimir o guardar como PDF» con `window.print()` y reglas `@media print` que dejan solo el libro; sin librerías de PDF) y el peso en el formulario y el detalle de la tarea (`Tareas.jsx`).
- Pruebas en `backend/tests/test_notas.py`.
- **Pendiente:** boletín del estudiante (hoy ve sus notas en «Mis tareas» pero no la final ponderada), notas por unidades o categorías, exportar al formato de un LMS (LTI/SSO).


## 29. Recuperar y cambiar la contraseña

- **Requiere cuentas y correo.** Esquema v6: tabla `restablecimientos` (`token_hash`, `usuario_id`, `expira_en`, `usado_en`). Lógica en `backend/app/recuperacion.py` (rutas) y `backend/app/correo.py` (SMTP con `smtplib`, sin dependencias nuevas). Variables: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_SEGURIDAD` (`starttls` | `ssl` | `ninguna`), `APP_URL` (dirección pública, sin barra final) y `RESTABLECER_MINUTOS` (60). **Sin `SMTP_HOST`, `SMTP_FROM` o `APP_URL` la recuperación queda apagada** (`correo.activo()`): `GET /api/auth/yo` devuelve `recuperacion: false`, la interfaz no ofrece «¿Olvidaste tu contraseña?» y `POST /api/auth/recuperar` responde 503. La contraseña SMTP solo vive en el `.env` del servidor: nunca en mensajes de error (`CorreoError` lleva solo el tipo de excepción), registros ni respuestas.
- **Pedir el enlace** (`POST /api/auth/recuperar`): responde **siempre lo mismo** exista o no el correo, y el envío va en segundo plano (`BackgroundTasks`) para que el tiempo tampoco delate si existe. Límite en memoria de 3 pedidos por correo+dirección y 10 por dirección cada hora (429; cuenta aunque el correo no exista). Un enlace nuevo anula el anterior. Una cuenta desactivada no recibe enlace. **El enlace sale de `APP_URL`, nunca de la cabecera Host** de la petición. Un fallo del correo se registra sin el token y no cambia la respuesta.
- **El token** es aleatorio (32 bytes), de un solo uso y vale `RESTABLECER_MINUTOS`; en la base solo se guarda su SHA-256. Llega como `/?restablecer=<token>`: `App.jsx` lo lee una vez, lo quita de la barra de direcciones, omite la introducción y muestra `Restablecer.jsx`.
- **Restablecer** (`POST /api/auth/restablecer`): valida la contraseña (8-128) **antes** de gastar el token; un enlace vencido, usado o inventado da el mismo 400. Cambia la contraseña, borra los enlaces de la cuenta, **cierra todos sus accesos** y levanta el bloqueo por intentos fallidos. No inicia sesión sola.
- **Cambiar la contraseña con la sesión abierta** (`POST /api/auth/cambiar-clave`, desde «Mi cuenta»): exige la actual y comparte el contador de intentos fallidos del acceso (429), cierra los demás equipos y deja abierto el actual.
- Pruebas en `backend/tests/test_recuperacion.py` (sin enviar correos reales; el envío SMTP se prueba con un servidor simulado). En un servidor real, prueba una vez con un correo tuyo: depende de tu SMTP.
- **Pendiente:** 2FA, notificar por correo cuando cambia la contraseña, recuperación asistida por un administrador cuando no hay SMTP.
