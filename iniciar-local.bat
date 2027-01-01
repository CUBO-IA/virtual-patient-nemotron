@echo off
setlocal
REM Demo con todo el modelo en esta PC: Ollama, guias con citas y reordenador, sin usar ninguna clave de API.
REM La primera vez descarga lo que falte; las siguientes solo comprueba y abre.
REM No cambia el .env: estos valores mandan sobre el solo en este arranque. Con iniciar.bat se usa lo que diga el .env.
set "LLM_PROVIDER=ollama"
set "RAG_ENABLED=true"
set "EMBED_PROVIDER=ollama"
set "REORDENADOR_ENABLED=true"
set "CALENTAR_MODELOS=true"
REM Muestra tambien pruebas, plan, control y Urgencias, con el aviso de contenido sin validar clinicamente
set "SEGUIMIENTO_DEMO=true"
REM 127.0.0.1 en vez de localhost: en Windows, localhost prueba antes IPv6 y cada llamada tarda mas
set "OLLAMA_URL=http://127.0.0.1:11434"
set "CHROMA_URL=http://127.0.0.1:8001"
REM En una demo larga, una pausa no debe sacar el modelo de la memoria
set "OLLAMA_KEEP_ALIVE=24h"
call "%~dp0iniciar.bat" local
