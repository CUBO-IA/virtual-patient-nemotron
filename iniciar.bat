@echo off
setlocal
cd /d "%~dp0"

echo ========================================================
echo         Iniciando Paciente Virtual
echo ========================================================
echo.

REM 1. Configuracion .env
if not exist ".env" (
    echo [INFO] Creando archivo .env...
    copy .env.example .env >nul
)

REM 2. Entorno virtual Python
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creando entorno virtual .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] No se pudo crear el entorno virtual. Instala Python 3.11+ y marca "Add to PATH".
        pause
        exit /b 1
    )
)
REM Instala dependencias si faltan (tambien repara una instalacion que se interrumpio antes)
.venv\Scripts\python.exe -c "import fastapi, edge_tts, chromadb, pypdf, anthropic" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Instalando dependencias de Python...
    .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
    if errorlevel 1 (
        echo [ERROR] Fallo la instalacion de dependencias. Revisa tu conexion a internet.
        pause
        exit /b 1
    )
)

REM 3. Datos de personas
if not exist "data\personas.json" (
    echo [INFO] Generando data\personas.json...
    .venv\Scripts\python.exe scripts\build_personas.py 150
)

REM 4. Validar casos clinicos
echo [INFO] Validando casos clinicos...
.venv\Scripts\python.exe scripts\validate_casos.py
if errorlevel 1 (
    echo [ERROR] La validacion fallo.
    pause
    exit /b 1
)

REM 5. Dependencias frontend
if not exist "frontend\node_modules" (
    echo [INFO] Instalando dependencias de frontend...
    cd frontend
    call npm install
    cd ..
)

REM 6. Demo local (iniciar-local.bat): prepara Ollama, el reordenador, las guias y Chroma
if /i not "%~1"=="local" goto :segun_env
curl -s --connect-timeout 2 http://127.0.0.1:8000/api/health >nul 2>&1
if not errorlevel 1 (
    echo [ERROR] Paciente Virtual ya esta abierto. Cierra las ventanas "Backend" y "Frontend" y vuelve a intentarlo.
    pause
    exit /b 1
)
echo [INFO] Preparando el modo local. La primera vez descarga varios GB y puede tardar bastante...
.venv\Scripts\python.exe scripts\preparar_local.py
if errorlevel 1 (
    pause
    exit /b 1
)
goto :levantar

:segun_env
REM Verificar Ollama (se omite si el modelo es una API; ver LLM_PROVIDER y las claves en .env)
REM No uses aqui el nombre LLM_PROVIDER: el backend lo heredaria y taparia lo que diga el .env
set "PROVEEDOR_ACTIVO=ollama"
for /f "delims=" %%a in ('.venv\Scripts\python.exe scripts\proveedor_llm.py') do set "PROVEEDOR_ACTIVO=%%a"
if /i not "%PROVEEDOR_ACTIVO%"=="ollama" (
    echo [INFO] Modelo por API: %PROVEEDOR_ACTIVO%. No se usa Ollama para conversar.
    goto :despues_de_ollama
)
echo [INFO] Verificando Ollama...
curl -s --connect-timeout 2 http://localhost:11434/api/tags >nul 2>&1
if not errorlevel 1 goto :ollama_activo
REM Sin Ollama instalado, "start" detiene este archivo: se avisa y se sigue en modo vista previa
where ollama >nul 2>&1
if errorlevel 1 (
    echo [AVISO] Ollama no esta instalado: la app abrira en MODO VISTA PREVIA.
    echo         Podras recorrer toda la interfaz, pero el paciente no respondera.
    goto :despues_de_ollama
)
echo [AVISO] Iniciando ollama serve...
start "Ollama" /min ollama serve
timeout /t 3 /nobreak >nul

:ollama_activo

REM 6b. Avisar si falta el modelo de lenguaje (no lo descarga solo: pesa unos 4.7 GB)
set "LLM_MODEL=qwen2.5:7b"
for /f "tokens=1,* delims==" %%a in ('findstr /b /i "LLM_MODEL=" .env') do set "LLM_MODEL=%%b"
ollama list 2>nul | findstr /i /c:"%LLM_MODEL%" >nul
if errorlevel 1 (
    echo [AVISO] No hay modelo de lenguaje: la app abrira en MODO VISTA PREVIA.
    echo         Podras recorrer toda la interfaz, pero el paciente no respondera.
    echo         Para activarlo: instala Ollama y ejecuta  ollama pull %LLM_MODEL%
)

:despues_de_ollama
REM 6c. RAG opcional: si RAG_ENABLED=true en .env, levanta Chroma con Docker
findstr /b /i "RAG_ENABLED=true" .env >nul 2>&1
if not errorlevel 1 (
    echo [INFO] RAG activado: levantando Chroma con Docker...
    docker compose up -d chroma
    if errorlevel 1 (
        echo [AVISO] No se pudo iniciar Chroma. Abre Docker Desktop. La app funcionara sin citas de guias.
    )
)

:levantar
REM 7. Levantar Backend
REM Sin --reload por defecto: reiniciar el servidor por cada cambio de codigo interrumpe las consultas en curso.
REM Para programar con recarga automatica usa iniciar-dev.bat (recarga solo al cambiar backend\).
set "RELOAD="
if /i "%~1"=="dev" set "RELOAD=--reload --reload-dir backend"
echo [INFO] Levantando Backend en :8000 %RELOAD%...
start "Paciente Virtual - Backend" cmd /k "cd /d "%~dp0" && .venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000 %RELOAD%"

REM 8. Levantar Frontend
echo [INFO] Levantando Frontend en :5173...
start "Paciente Virtual - Frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo.
echo ========================================================
echo Abriendo navegador en http://localhost:5173 ...
echo ========================================================
REM Espera a que respondan el backend y el frontend (hasta un minuto) para no abrir una pagina con error
set /a INTENTOS=0
:esperar
curl -sf --connect-timeout 2 http://localhost:5173/api/health >nul 2>&1
if not errorlevel 1 goto :abrir
set /a INTENTOS+=1
if %INTENTOS% geq 30 goto :abrir
timeout /t 2 /nobreak >nul
goto :esperar

:abrir
start http://localhost:5173

exit /b 0
