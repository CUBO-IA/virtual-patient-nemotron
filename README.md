# Paciente Virtual

Simulador de entrevistas clínicas para estudiantes de medicina. El estudiante conversa por chat (y escucha por voz) con un **paciente virtual salvadoreño**, descubre qué tiene, propone un diagnóstico y recibe una evaluación con el diagnóstico real.

> **Casos ficticios, solo para práctica educativa. No sustituye consejo ni diagnóstico médico.**

- Las personas salen de **Nemotron-Personas-El-Salvador** (NVIDIA): sexo, edad, ocupación, zona y nivel educativo reales de la distribución del país.
- El modelo de lenguaje usa la API cuya clave pongas en `.env` (Gemini, Anthropic u OpenRouter). Sin claves, corre **en tu computadora** con Ollama.
- Docker es **opcional**: solo se usa para el RAG de guías clínicas (citas en la evaluación).

## Qué hace

| Función | Detalle |
|---|---|
| 8 casos clínicos | Dengue, enfermedad renal crónica, diabetes tipo 2, crisis hipertensiva, trauma por accidente de tránsito, gastroenteritis, neumonía y depresión. |
| Paciente coherente | Cada caso se asigna a una persona compatible (sexo, edad, zona y ocupación típicas). El perfil social de la persona ayuda a responder sobre su hogar, alimentación, actividad y trabajo cuando se lo preguntan y el caso no define esos temas. Habla en español salvadoreño, trata de usted al doctor y no revela el diagnóstico. |
| Chat en streaming | El paciente responde en 2-4 frases con algo de emoción y muletillas propias (distintas en cada paciente), y cuenta los síntomas poco a poco, solo si se le pregunta. La voz lee el texto tal como se ve, con la «j» de la aspiración en los pacientes del oriente. |
| Voz | 20 voces latinoamericanas repartidas por sexo y edad, con tono y ritmo según la edad. Cada paciente conserva siempre la suya. |
| Personaje | «Ver paciente» muestra una ilustración (24 personajes según sexo, edad, peso y ocupación) que parpadea y mueve la boca con la voz. |
| Vista de escritorio | Es la vista con la que se abre cada consulta: el paciente de cuerpo completo, sentado frente a tu escritorio. Tocas su cuerpo para empezar una pregunta y los objetos del escritorio para ver el expediente, tomar signos, pedir pruebas o releer la conversación. «Ver como chat» cambia a la vista clásica, que también se abre con `http://localhost:5173/?vista=clasica`. Las tareas, los exámenes y las urgencias usan siempre la clásica. |
| Pistas | Tres niveles de pista sin revelar el diagnóstico; cada una resta puntos. |
| Glosario | Términos coloquiales y de salud con ayuda emergente (35 entradas). |
| Evaluación | Puntaje 0-100, diagnóstico real, qué preguntaste y qué faltó, señales de alarma y retroalimentación del modelo (texto plano, 3-5 frases). |
| «¿Por qué?» | Junto a cada prueba, medicamento, indicación y disposición de la evaluación, el modelo explica el porqué de la decisión. Con guías cargadas cita fragmentos; sin ellas razona en general (siempre marcado como generado con IA y sin validar). |
| Modo Urgencias | Práctica aparte: reconoce señales de alarma y elige prioridad (rojo/amarillo/verde) y acción contra el reloj. Solo en modo demostración. |
| Introducción | Escena animada en pixel art con música y dos diapositivas al abrir la app (`?intro=0` la omite). |
| Peso, estatura y signos vitales | «Ver datos personales» muestra peso, estatura e IMC (sintéticos, por persona). El botón **Tomar signos vitales** da temperatura, presión, frecuencia cardíaca y respiratoria y saturación de oxígeno según el caso; no puntúan. Como pruebas y plan, son un borrador **sin validar clínicamente**: solo en modo demostración o con el caso validado. |
| Pruebas, plan y control | Módulos opcionales: pides pruebas (hemograma, radiografía…), indicas un plan de tratamiento y ves cómo evoluciona el paciente a los N días. **Solo se activan en casos validados por un profesional de la salud** (ver más abajo). |
| RAG (opcional) | Con guías clínicas cargadas, la evaluación cita fragmentos de referencia. |

## Cómo funciona

```
Navegador ──► React (Vite) :5173 ──/api──► FastAPI :8000 ──► Ollama :11434   (modelo local, usa la GPU)
                                               │
                                               ├──► Chroma :8001  (Docker, opcional: guías clínicas)
                                               └──► Internet: voz (Edge TTS) y avatares (DiceBear)
```

- El **diagnóstico y las listas de verificación nunca salen del servidor** hasta que el estudiante pulsa «Ver evaluación».
- Solo el backend habla con Ollama y con Chroma.
- El RAG **no** alimenta al paciente (filtraría el diagnóstico); solo mejora la retroalimentación final.
- Si Chroma o la voz fallan, la app sigue funcionando sin citas o sin audio.

## Requisitos

| Qué | Para qué | Notas |
|---|---|---|
| Windows 10/11 | `iniciar.bat` | En otros sistemas, usa la ejecución manual. |
| Python 3.11+ | Backend | Marca «Add to PATH» al instalar. |
| Node.js 18+ | Frontend | |
| [Ollama](https://ollama.com) | Modelo local | `ollama pull qwen2.5:7b` (≈4,7 GB). |
| GPU NVIDIA (recomendada) | Velocidad | Con una RTX 4050 de 6 GB mide ≈22 tok/s. Sin GPU funciona, más lento. |
| Docker Desktop (opcional) | RAG con Chroma | Solo si quieres citas de guías. |
| Internet | Voz y avatares | Sin internet el chat funciona, pero no hay voz ni avatar. |

## Inicio rápido (Windows)

```powershell
git clone https://github.com/mariomarroquin3/virtual-patient.git
cd virtual-patient
ollama pull qwen2.5:7b
.\iniciar.bat
```

`iniciar.bat` (o `run.bat`) hace todo esto por ti:

1. Crea `.env` desde `.env.example` si no existe.
2. Crea `.venv` e instala las dependencias de Python (y las repara si una instalación se interrumpió).
3. Valida los 8 casos clínicos.
4. Instala las dependencias del frontend.
5. Arranca Ollama si no está corriendo y **avisa si falta el modelo**.
6. Si `RAG_ENABLED=true` en `.env`, levanta Chroma con Docker.
7. Abre el backend, el frontend y el navegador en <http://localhost:5173>.

**Todo local, para una demo:** `iniciar-local.bat` usa Ollama aunque el `.env` tenga claves de API, sin cambiar el `.env`. La primera vez descarga lo que falte (los modelos de Ollama, el reordenador, Chroma y las guías de la OPS) e indexa las guías; las siguientes solo comprueba y abre. No necesita Docker. También muestra pruebas, plan, control y Urgencias (`SEGUIMIENTO_DEMO=true`), con el aviso de contenido sin validar. Solo hay que instalar Ollama y, para tener citas de todas las guías, guardar a mano dos PDF cuyos enlaces muestra la ventana. Cierra antes las ventanas de un arranque anterior. La voz y los avatares siguen necesitando internet.

El backend arranca **sin recarga automática**, para que un cambio de código no reinicie el servidor en medio de una consulta. Si vas a programar, usa `iniciar-dev.bat`: recarga el backend al cambiar archivos de `backend\`. Aun así, las sesiones se guardan en disco (ver más abajo) y sobreviven a la recarga.

> Las 150 personas ya vienen en el repositorio (`data/personas.json`); no hace falta descargar el dataset.

Cada persona incluye un perfil social breve extraído de los textos fuente del dataset. En modo consulta, el prompt comparte solo el dato social que corresponde a la pregunta actual y solo cuando el caso no cubre ese tema; en preguntas clínicas y urgencias no lo añade. No se envía en la respuesta de creación de sesión. Para regenerar los perfiles desde el dataset (requiere acceso a Hugging Face y Ollama con `qwen2.5:7b`):

```powershell
.\.venv\Scripts\python.exe scripts\build_personas.py 150
.\.venv\Scripts\python.exe scripts\extraer_fuente_personas.py
.\.venv\Scripts\python.exe scripts\generar_perfiles.py
```

`data/personas_fuente.json` es un archivo local ignorado por git; no se necesita para ejecutar una copia del proyecto porque `data/personas.json` ya incluye los perfiles.

## Ejecución manual

```powershell
# Backend (:8000)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000 --reload
```

```powershell
# Frontend (:5173), en otra terminal
cd frontend
npm install
npm run dev
```

## Configuración (`.env`)

| Variable | Por defecto | Qué hace |
|---|---|---|
| `OLLAMA_URL` | `http://localhost:11434` | Dónde está Ollama. |
| `LLM_MODEL` | `qwen2.5:7b` | Modelo local (Ollama) o el de `openai`. `qwen2.5:3b` es más rápido. |
| `LLM_PROVIDER` | `auto` | `auto` usa la primera clave que encuentre (Gemini, Anthropic, OpenRouter) y, sin claves, `ollama`. También se puede fijar: `gemini`, `anthropic`, `openrouter`, `ollama` u `openai` (otra API con ese formato). |
| `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY` | — | Claves. Viven solo en el `.env` del servidor: no llegan al navegador, ni a `/api/health`, ni a los mensajes de error. |
| `GEMINI_RESPALDO` | `gemini-3.5-flash-lite` | Modelo que contesta si el principal de Gemini está saturado o no responde. Vacío: sin respaldo. |
| `GEMINI_MODEL`, `ANTHROPIC_MODEL`, `OPENROUTER_MODEL` | `gemini-3.8-flash`, `claude-opus-5-6`, `google/gemini-3.8-flash` | Modelo de cada API. |
| `LLM_BASE_URL`, `LLM_API_KEY` | — | Solo con `openai`: URL de la API y su clave. |
| `LLM_EXTRA_BODY` | `{}` | Solo con `openai`: campos extra del cuerpo en JSON, p. ej. `{"reasoning_effort": "none"}` para Gemini 2.5. |
| `LLM_TIMEOUT`, `LLM_REINTENTOS`, `LLM_MAX_TOKENS_PARAM` | `120`, `2`, `max_tokens` | Solo con `openai`: espera máxima (s), reintentos ante 429/5xx y nombre del parámetro del límite de tokens (`max_completion_tokens` en algunas APIs). |
| `NUM_CTX` | `2048` | Contexto. Con 6 GB de VRAM, 2048 mantiene el modelo casi entero en GPU. |
| `OLLAMA_KEEP_ALIVE` | `30m` | Cuánto deja Ollama los modelos en memoria sin uso. `iniciar-local.bat` usa `24h`. |
| `RAG_ENABLED` | `false` | Activa las citas de guías clínicas. |
| `EMBED_PROVIDER` | `ollama` | Embeddings del RAG: `ollama` (local) u `openrouter` (el mismo `bge-m3`, con `OPENROUTER_API_KEY`). |
| `EMBED_MODEL` | `bge-m3` | Modelo de embeddings (solo RAG). |
| `EMBED_EN_CPU` | `true` | Los embeddings del RAG corren en CPU para no expulsar al modelo de lenguaje de una GPU de 6 GB (sin esto, cada consulta con RAG recarga el 7B: ≈17 s en vez de ≈5 s). |
| `CRAG_ENABLED` | `true` | El modelo revisa los fragmentos antes de citarlos y, si no sirven, reformula la búsqueda. Con `false` solo se cita lo que nombra la decisión. |
| `REORDENADOR_ENABLED` | `true` | Con el reordenador descargado: en Ollama elige las citas en lugar del modelo de lenguaje; en Gemini elige los fragmentos que Gemini califica. Con `false` no se usa. |
| `CHROMA_URL` | `http://localhost:8001` | Dónde está Chroma (solo RAG). |
| `PENALIZACION_PISTA` | `0.5` | Puntos que resta cada pista. |
| `SESIONES_TTL_HORAS` | `24` | Cuántas horas se conserva en disco una consulta guardada. |
| `MAX_SESIONES_DISCO` | `500` | Máximo de consultas guardadas; al pasarse se borran las más antiguas. |
| `SESIONES_DIR` | `.sesiones` | Carpeta donde se guardan (no se sube al repositorio). |
| `AB_VISTA` | `false` | Con `false` las consultas abren en la vista de escritorio. Con `true` se hace la prueba A/B: cada navegador empieza por la vista clásica o la de escritorio al azar y alterna en cada consulta. Los resultados quedan en `.datos/ab_vista.jsonl` (`AB_VISTA_ARCHIVO`) y se resumen con `python scripts/comparar_vistas.py`. |
| `SEGUIMIENTO_DEMO` | `false` | Activa pruebas, plan y control aunque el caso **no** esté validado. Solo para demostraciones: la interfaz muestra «Contenido sin validar clínicamente». |
| `CORS_ORIGINS` | `http://localhost:5173` | Orígenes permitidos por el backend. |

## Modelo: APIs o todo local

Pon **una** clave en `.env` y reinicia el backend; no hace falta nada más:

```
GEMINI_API_KEY=pon-aqui-tu-clave
```

| Proveedor | Clave | Modelo por defecto |
|---|---|---|
| [Gemini](https://ai.google.dev/gemini-api/docs/openai) | `GEMINI_API_KEY` | `gemini-3.8-flash` |
| [Anthropic](https://platform.claude.com/docs) | `ANTHROPIC_API_KEY` | `claude-opus-5-6` (exige retención de datos de 30 días) |
| [OpenRouter](https://openrouter.ai/docs) | `OPENROUTER_API_KEY` | `google/gemini-3.8-flash` |
| Ollama, todo local | ninguna | `qwen2.5:7b` |

- Con varias claves se usa la primera de la tabla; para elegir otra, fija `LLM_PROVIDER`. Para trabajar todo local aunque haya claves: `LLM_PROVIDER=ollama`.
- Cualquier otro servicio con el formato de OpenAI (vLLM, llama.cpp, LM Studio, Azure OpenAI…) funciona con `LLM_PROVIDER=openai`, `LLM_BASE_URL`, `LLM_API_KEY` y `LLM_MODEL`.
- El costo de la API lo paga el dueño de la clave. Revisa en la documentación del proveedor el nombre vigente del modelo.
- `iniciar.bat` no arranca Ollama si el modelo es una API. Los embeddings del RAG siguen usando Ollama con `bge-m3`, salvo con `EMBED_PROVIDER=openrouter`; sin embeddings, el RAG busca solo por palabras.
- Los prompts están afinados con `qwen2.5:7b`: al cambiar de modelo, revisa que el paciente no revele el diagnóstico y hable en español salvadoreño (`scripts/auditar_habla.py`).
- Las conversaciones salen al proveedor: los casos y las personas son ficticios, pero no escribas datos reales de personas en el chat.
- `/api/health` muestra `proveedor` y si el modelo aparece en la API; el resultado se recuerda 60 s.

## RAG con Docker (opcional)

Sirve para que la evaluación cite guías clínicas reales, con su página. Sin documentos en `data/guias/`, el RAG no devuelve citas.

Antes de citar, el sistema corrige la búsqueda (CRAG): el modelo califica cada fragmento, descarta los que no hablan de la decisión y, si ninguno sirve, reformula y busca una vez más. Si la guía no respalda la decisión, no cita nada. Nunca busca en internet.

**Reordenador (opcional).** Con Ollama, un reordenador que corre en la CPU puede elegir las citas en lugar del modelo de lenguaje: encuentra más páginas correctas y es mucho más rápido, pero algunas citas más no hablan de la decisión. Con Gemini, elige los fragmentos que Gemini califica y solo se citan los que hablan de la decisión. Se activa al descargarlo (590 MB):

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-reordenador.txt
.\.venv\Scripts\python.exe scripts\descargar_reordenador.py
```

**Si ya tenías guías indexadas, vuelve a ejecutar la ingesta:** los fragmentos ahora se guardan en otra colección.

```powershell
# 1. Modelo de embeddings (≈1,2 GB)
ollama pull bge-m3

# 2. Chroma en Docker (abre Docker Desktop antes)
docker compose up -d chroma

# 3. Coloca guías públicas o de licencia abierta en data/guias/
#    El nombre del archivo debe ser el guia_ref del caso: dengue.md, erc.pdf, dm2.txt ...
#    Varias guías para un caso: hipertension.pdf, hipertension__hearts.pdf
#    (ver data/guias/README.md)

# 4. Indexar
.\.venv\Scripts\python.exe scripts\ingest_guias.py

# 5. Activar en .env y reiniciar el backend
#    RAG_ENABLED=true
```

Comprueba que está activo en <http://localhost:8000/api/health>: debe mostrar `"rag": true`.

## Cómo mostrar Ollama y Docker mientras se usan (demos)

Ollama y Docker trabajan en segundo plano; para que el público los vea, abre estas ventanas junto a la app:

| Qué quieres mostrar | Cómo |
|---|---|
| Modelo cargado y si usa GPU | `ollama ps` (columna `PROCESSOR`: p. ej. `100% GPU`) |
| Uso de la GPU en vivo | `nvidia-smi -l 1`, o Administrador de tareas → Rendimiento → GPU |
| Velocidad real del modelo | `ollama run qwen2.5:7b --verbose "Hola"` → línea `eval rate` (tokens/s) |
| Chroma funcionando | Docker Desktop → Containers → `paciente-virtual-chroma` → Logs / Stats |
| Logs y consumo de Chroma | `docker compose logs -f chroma` y `docker stats` |
| Estado de todo el sistema | <http://localhost:8000/api/health> (Ollama, modelo, datos, RAG) |
| Documentación de la API | <http://localhost:8000/docs> |
| Registro del backend | La ventana «Paciente Virtual - Backend» |

La insignia junto al título de la app (● En línea / Sin LLM) indica si el modelo responde.

## Cuentas y panel del docente (opcional)

Por defecto la app es anónima, sin cuentas. Para usarla con un curso, actívalas en el `.env`:

```
AUTH_MODE=opcional                 # «obligatoria» exige entrar para practicar; «off» (por defecto) las apaga
ADMIN_EMAIL=tu.correo@universidad.edu
COOKIE_SECURE=true                 # solo si sirves la app por HTTPS
```

1. Crea tu cuenta con ese correo: queda como administrador. (Sin `ADMIN_EMAIL`, la primera cuenta creada desde el mismo equipo es la administradora; no lo uses así en un servidor.)
2. En **Panel docente** crea un grupo y comparte su código de 6 caracteres. Para sumar a otro docente, genera un código de invitación (un solo uso).
3. Los estudiantes crean su cuenta con el código del grupo y practican como siempre. Tú ves el resumen (qué preguntas omiten más, promedio por caso), sus resultados y puedes exportarlos a CSV.

- **Privacidad:** el docente ve resultados (puntaje, preguntas omitidas, el diagnóstico que escribieron), no las conversaciones. El estudiante puede borrar su cuenta y todos sus resultados.
- Los datos van a SQLite (`.datos/app.db`, o `DB_PATH`); haz copia de ese archivo si lo usas en serio. Las contraseñas se guardan con scrypt.
- Aún no incluye: inicio de sesión institucional (SSO/LTI) ni recuperación de contraseña.

### Tareas y exámenes

En la pestaña **Tareas** del panel docente creas una asignación para un grupo: un caso (el que elijas o uno al azar), el nivel, una ventana de apertura y cierre, el número de intentos y, si quieres, un límite de tiempo.

- **Práctica:** como una consulta normal, con pistas y guía de anamnesis.
- **Examen:** sin pistas ni guía, sin «¿Por qué?» hasta que cierre el plazo y con el cronómetro aplicado en el servidor (pasado el límite ya no se puede preguntar; el diagnóstico y el plan sí se pueden entregar, marcados «fuera de tiempo»).
- **Resultado diferido:** con «mostrar al cierre», el estudiante solo ve «Entregado» y recibe su puntaje cuando vence el plazo o cuando el docente pulsa **Cerrar plazo ahora**.
- Con varios intentos cuenta el mejor. Si el estudiante recarga la página a mitad de una consulta, la retoma donde la dejó. Las urgencias no se pueden asignar todavía.
- El docente puede exportar el CSV de la tarea; los estudiantes ven sus pendientes en **Mis tareas**.

## Módulos clínicos: pruebas, plan y control

Cierran el ciclo clínico después de la entrevista. Detalle del diseño en [SEGUIMIENTO.md](SEGUIMIENTO.md).

1. **Pruebas:** una pestaña junto al chat con un catálogo único (22 pruebas, el mismo para todos los casos). Cada resultado sale de datos escritos, nunca lo inventa el modelo. Algunos niveles limitan la cantidad o el costo.
2. **Plan de tratamiento:** al terminar, tras el diagnóstico, eliges disposición, medicamentos e indicaciones. Se compara con un plan esperado; un medicamento contraindicado genera una **alerta de seguridad** y, en el nivel Avanzado, impide aprobar. Las dosis son informativas (no se puntúan).
3. **Control:** el paciente vuelve y cuenta cómo evolucionó según lo que decidiste (mejora, mejora parcial o empeora). Es un texto pregrabado elegido por reglas.

**Importante:** estos módulos solo se activan en un caso con `revision_clinica.estado: "validado"` y un revisor real (`revisado_por`, `fecha`, `fuente`). Hoy los 8 casos están en `pendiente`: el contenido clínico lo redactó una IA y **nadie lo ha revisado**. Por eso, por defecto, la aplicación funciona como antes (entrevista, diagnóstico y puntaje clásico).

Para demostrarlos antes de tener revisión médica:

```powershell
# en .env
SEGUIMIENTO_DEMO=true
```

Con eso aparecen la pestaña «Pruebas» y el paso del plan, con el aviso visible de contenido sin validar. Cuando un médico revise un caso, cambia su `revision_clinica` a `validado` con su nombre, fecha y la guía en la que se basó; el validador (`scripts\validate_casos.py`) rechaza `validado` sin esos datos.

## Modo Urgencias (borrador de demostración)

El modo de práctica independiente propone reconocer señales de alarma y elegir prioridad y acción. Sus cinco casos (rojo, amarillo y verde) están en `data/urgencias.json` y todos permanecen pendientes de revisión clínica. Para habilitarlo en una demostración local, configura `SEGUIMIENTO_DEMO=true`; el aviso de contenido sin validar permanece visible. Valida su estructura con `python scripts/validate_urgencias.py`. No usar como orientación para emergencias reales.

## Pruebas y validaciones

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe scripts\validate_casos.py          # integridad de los 8 casos
.\.venv\Scripts\python.exe -m pytest backend\tests -q         # ~130 pruebas (no necesitan Ollama)
cd frontend; npm run build                                     # compila el frontend
```

Las pruebas incluyen que ni la API ni el prompt del paciente expongan el diagnóstico.

## Estructura

```
├─ iniciar.bat · run.bat        arranque con un clic (Windows)
├─ iniciar-local.bat            lo mismo, con todo el modelo en la PC (demo)
├─ docker-compose.yml           Chroma (opcional), versión fijada
├─ .env.example                 configuración de ejemplo
├─ data/
│  ├─ personas.json             150 adultos del dataset con perfil social
│  ├─ casos.json                8 casos clínicos ficticios
│  ├─ glosario.json             términos médicos
│  └─ guias/                    guías clínicas para el RAG
├─ scripts/                     build_personas · extraer_fuente_personas · generar_perfiles · validate_casos · ingest_guias
├─ backend/app/                 FastAPI: sesiones, prompts, evaluación, voz, RAG
├─ backend/tests/               pytest
└─ frontend/src/                React: chat, ficha del paciente, resultados
```

## Modo vista previa (sin Ollama)

Pensado para quien solo necesita **ver o editar la interfaz** (diseño, textos, estilos) en un equipo sin Ollama ni GPU. Si el servidor no encuentra Ollama o el modelo, la app abre sola en modo vista previa:

- Aparece la insignia «Vista previa» y un banner azul con el motivo y un botón **Reintentar conexión**.
- Se puede recorrer **todo**: selector de niveles, ficha del paciente, pestaña de pruebas, plan de tratamiento, resultados y progreso. También funcionan las pistas.
- El paciente espera a que le hablen, igual que con el modelo. El campo trae escrito un saludo de **ejemplo**: al pulsar «Enviar», el paciente responde con su motivo de consulta (marcados «ejemplo», no se envían ni cuentan como preguntas) y se habilita «Terminar y diagnosticar».
- **Solo se bloquea escribir otros mensajes:** después del saludo, el campo de texto y el micrófono quedan desactivados.
- La evaluación funciona igual, con la retroalimentación automática en lugar de la del modelo.

Cómo arrancarlo en un equipo sin Ollama: `iniciar.bat` (avisa y sigue), o a mano el backend y el frontend como en [Ejecución manual](#ejecución-manual). Las voces y los avatares siguen necesitando internet.

Otras formas de usarlo:

- **Forzarlo aunque haya Ollama:** abre `http://localhost:5173/?vista_previa=1`.
- **Dos backends a la vez** (por ejemplo, uno sin Ollama para probar este modo): en PowerShell, `$env:API_TARGET="http://localhost:8010"; npm run dev -- --port 5180` hace que ese frontend use ese backend.

## Solución de problemas

| Síntoma | Qué hacer |
|---|---|
| Insignia «Vista previa» y banner azul | No hay Ollama o falta el modelo: abre Ollama o ejecuta `ollama serve` y pulsa «Reintentar conexión». Ver [Modo vista previa](#modo-vista-previa-sin-ollama). |
| Aviso «El modelo … no está descargado» | `ollama pull qwen2.5:7b`. |
| El paciente responde lento | Cierra programas que usen la GPU; prueba `LLM_MODEL=qwen2.5:3b` o `NUM_CTX=2048`. |
| No suena la voz o no carga el avatar | Revisa tu conexión a internet; ambos son servicios externos. |
| `docker compose` falla con «cannot find the file specified» | Docker Desktop está apagado: ábrelo y espera a que diga «Running». |
| `"rag": false` con RAG activado | Verifica `docker ps`, que `RAG_ENABLED=true` y que Chroma responda en <http://localhost:8001/api/v2/heartbeat>. |
| Puerto 8000 o 5173 ocupado | Cierra la ventana anterior del backend o frontend. |
| «Sesión no encontrada» a mitad de una consulta | El servidor ya no tiene esa consulta. Antes pasaba cada vez que se reiniciaba (p. ej. `--reload` al editar código); ahora las consultas se guardan en `.sesiones\` y se recuperan solas. Solo ocurre si la consulta tiene más de 24 h, se borró la carpeta o la sesión se creó antes de esta mejora. La app avisa y vuelve al selector sin perder tu progreso. |
| El RAG no devuelve citas | Falta ejecutar `scripts\ingest_guias.py` o no hay documentos en `data/guias/`. |

## Limitaciones conocidas

- Los casos **no han sido revisados por un profesional de la salud**.
- La evaluación usa palabras clave sobre lo que pregunta el estudiante: no entiende negaciones ni paráfrasis lejanas.
- El modelo local de 7B a veces cuenta más síntomas de los esperados en una sola respuesta.
- Las sesiones viven en memoria: al reiniciar el backend se pierden.

## Créditos y licencias

- Personas: [Nemotron-Personas-El-Salvador](https://huggingface.co/datasets/nvidia/Nemotron-Personas-El-Salvador) de NVIDIA, desarrollado con la Agencia Nacional de IA de El Salvador (ANIA) y WideLabs, bajo licencia **CC BY 4.0**. Los datos son sintéticos y no identifican a personas reales.
- Modelo de lenguaje: Qwen2.5 (vía Ollama). Voz: Microsoft Edge TTS. Avatares: DiceBear.
- Este repositorio todavía no incluye un archivo `LICENSE`.

## Introducción animada

Al abrir la app se muestra una pequeña historia en pixel art (un estudiante de medicina, de noche, preocupado por sus prácticas, descubre Paciente Virtual) con música de fondo y dos diapositivas. Se ve una vez por sesión del navegador. `http://localhost:5173/?intro=1` la fuerza, `?intro=0` la omite y el botón **Intro** de la cabecera la repite. La música se genera en el navegador (no hay archivos de audio) y empieza solo después de pulsar «Comenzar con música».
