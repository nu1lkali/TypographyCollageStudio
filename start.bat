@echo off
setlocal
cd /d "%~dp0"

set PY=python
where python >nul 2>nul || (
  echo [!] 没找到 python，请先安装 Python 3.11 以上版本并勾选 Add to PATH
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] 创建虚拟环境 ...
  %PY% -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install -q -U pip
)

echo [2/3] 检查依赖 ...
".venv\Scripts\python.exe" -c "import fastapi, PIL, fontTools, numpy, reportlab" 2>nul || (
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :fail
)

if not exist "web\index.html" (
  echo [3/3] 首次运行，构建前端 ...
  pushd frontend
  if not exist node_modules call npm install || (popd & goto :fail)
  call npm run build || (popd & goto :fail)
  popd
)

echo.
echo   Typography Collage Studio
echo   http://127.0.0.1:8765
echo.
start "" http://127.0.0.1:8765
".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
exit /b 0

:fail
echo.
echo [x] 启动失败，请检查上面的报错。
pause
exit /b 1
