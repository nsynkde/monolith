@echo off
rem Runs Python with the Unreal Engine's bundled interpreter (see uepy). Override with UE_PYTHON.
rem   Plugins\Monolith\Scripts\nsynk\uepy.cmd Plugins\Monolith\Scripts\nsynk\mono.py sig material
setlocal
if defined UE_PYTHON goto run
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uepy_find.ps1"`) do set "UE_PYTHON=%%P"
if not defined UE_PYTHON (echo uepy: engine Python not found, set UE_PYTHON 1>&2 & exit /b 2)
:run
"%UE_PYTHON%" -I -X utf8 %*
