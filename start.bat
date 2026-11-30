:: 启动本地服务。优先用项目里的 .venv；没有就自动建一个并装依赖。
:: 从 GitHub 克隆后可以直接双击本文件：web/ 已随仓库一起提供，不需要 Node。
@echo off
setlocal
cd /d "%~dp0"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  where python >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo [!] 没找到 Python。请装 Python 3.11+，安装时勾选 Add Python to PATH。
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] 创建虚拟环境 ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
  ".venv\Scripts\python.exe" -m pip install -q -U pip
)

echo [2/3] 检查依赖 ...
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, PIL, fontTools, numpy, reportlab, pikepdf" >nul 2>nul
if errorlevel 1 (
  echo       首次安装依赖，可能需要几分钟 ...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
)

if not exist "web\index.html" (
  echo [3/3] web/ 不存在，尝试现场构建前端 ...
  where npm >nul 2>nul
  if errorlevel 1 (
    echo [!] 仓库里应该自带 web/ 构建产物。当前文件缺失，又没有 npm，
    echo     请重新克隆仓库，或安装 Node 后执行 frontend 目录下的 npm install ^&^& npm run build。
    pause
    exit /b 1
  )
  pushd frontend
  if not exist node_modules call npm install
  if errorlevel 1 (popd & goto :fail)
  call npm run build
  if errorlevel 1 (popd & goto :fail)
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
