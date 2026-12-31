@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" goto venv
where python >nul 2>&1
if not errorlevel 1 goto system
where py >nul 2>&1
if not errorlevel 1 goto launcher
echo 未找到 Python，请先按 README.md 安装 Python 及依赖。
pause
exit /b 1

:venv
".venv\Scripts\python.exe" -X utf8 "workspace\scripts\launch.py"
goto finish

:system
python -X utf8 "workspace\scripts\launch.py"
goto finish

:launcher
py -3 -X utf8 "workspace\scripts\launch.py"

:finish
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
