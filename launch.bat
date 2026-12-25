@echo off
chcp 65001 >/dev/null
setlocal
cd /d "%~dp0"
title Project Leaf

if not exist ".venv\Scripts\python.exe" goto :create_venv
goto :after_venv

:create_venv
echo 首次运行：正在创建虚拟环境并安装依赖，请稍候...
python -m venv .venv
if errorlevel 1 goto :fail_python
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail_pip

:after_venv
if not exist ".env" if exist ".env.example" copy /y ".env.example" ".env" >/dev/null

".venv\Scripts\python.exe" -m src.launcher
if errorlevel 1 goto :fail_launch
goto :eof

:fail_python
echo.
echo 未找到 Python，请先安装 Python 3.14 并勾选 "Add python.exe to PATH"。
pause
exit /b 1

:fail_pip
echo.
echo 依赖安装失败，请检查网络后重试。
pause
exit /b 1

:fail_launch
echo.
pause
exit /b 1
