@echo off
setlocal
title Warrencito
rem Ir a la carpeta donde esta este archivo, aunque se abra con doble clic o desde un acceso directo
cd /d "%~dp0"

echo.
echo    Warrencito - Screener fundamental de CEDEARs
echo    ---------------------------------------------
echo.

rem 1. Crear el entorno virtual (solo la primera vez)
if exist ".venv\Scripts\python.exe" goto deps
echo Creando el entorno virtual (solo la primera vez)...
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if not exist ".venv\Scripts\python.exe" goto nopython

rem 2. Instalar dependencias si requirements.txt cambio desde la ultima vez
:deps
fc /b requirements.txt ".venv\requirements.installed" >nul 2>nul
if not errorlevel 1 goto run
echo Instalando dependencias (puede tardar unos minutos)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto piperror
copy /y requirements.txt ".venv\requirements.installed" >nul

rem 3. Abrir la app
:run
echo.
echo Abriendo Warrencito en el navegador...
echo Para cerrar la app, cerra esta ventana o apreta Ctrl+C.
echo.
".venv\Scripts\python.exe" -m streamlit run app.py
if errorlevel 1 pause
goto end

:nopython
echo.
echo No se pudo crear el entorno virtual.
echo Verifica que Python este instalado y que al instalarlo hayas marcado "Add Python to PATH".
echo Descarga: https://www.python.org/downloads/
pause
goto end

:piperror
echo.
echo Hubo un error instalando las dependencias. Revisa tu conexion a internet y volve a intentar.
pause

:end
endlocal
