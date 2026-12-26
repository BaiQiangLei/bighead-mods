@echo off
chcp 65001 >nul
title bighead-mods 安装/更新
cd /d "%~dp0"
echo ==========================================
echo   bighead-mods Mod 安装/更新工具
echo   把目标文件夹拖到这个窗口里也行
echo ==========================================
if not "%~1"=="" (
    set "DIR=%~1"
    goto run
)
set /p "DIR=请输入 VODKA 文件夹路径(如 C:\game\gta6\vodka-continued-win64-1.0.2): "
:run
set "DIR=%DIR:"=%"
if "%DIR%"=="" goto end
bighead-mods.exe --target "%DIR%"
echo.
echo 执行结束（上面看到“跳过”表示已是最新，红字报错请截图）。
:end
pause
