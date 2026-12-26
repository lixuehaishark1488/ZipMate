@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ========================================
echo   ZipMate Windows EXE 一键打包
echo ========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.10 ~ 3.12 并勾选 Add to PATH。
    pause
    exit /b 1
)

if not exist .venv (
    echo [1/4] 创建虚拟环境 .venv ...
    python -m venv .venv
    if errorlevel 1 (echo [失败] 虚拟环境创建失败 & pause & exit /b 1)
)
call .venv\Scripts\activate.bat

echo [2/4] 安装依赖 ...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (echo [失败] 依赖安装失败 & pause & exit /b 1)

echo [3/4] 打包单文件 EXE ...
python -m PyInstaller --clean --noconfirm ZipMate.spec
if errorlevel 1 (echo [失败] 打包失败 & pause & exit /b 1)

echo [4/4] 完成！
echo.
echo   成品位置：%~dp0dist\ZipMate.exe
echo   安装右键菜单：dist\ZipMate.exe --install-menu
echo   卸载右键菜单：dist\ZipMate.exe --uninstall-menu
echo.
pause
