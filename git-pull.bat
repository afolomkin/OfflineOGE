@echo off
chcp 65001 >nul
setlocal

echo ============================================
echo  Обновление OfflineOGE из GitHub
echo ============================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo Git не установлен на этом компьютере.
    echo.
    echo Проще всего поставить GitHub Desktop: https://desktop.github.com/
    echo Или скачайте ZIP с https://github.com/afolomkin/OfflineOGE
    echo и скопируйте папку app и файл start.py поверх программы.
    echo.
    pause
    exit /b 1
)

echo 1. Резервная копия баз данных...
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set STAMP=%%i
if not exist "backup" mkdir "backup"
if exist "fle13112026\database.db" copy /y "fle13112026\database.db" "backup\database_%STAMP%.db" >nul
if exist "fle13112026\drafts.db"   copy /y "fle13112026\drafts.db"   "backup\drafts_%STAMP%.db"   >nul
echo    копии лежат в папке backup
echo.

echo 2. Получение изменений с GitHub...
git pull

if errorlevel 1 (
    echo.
    echo ============================================
    echo Обновление не удалось.
    echo.
    echo Если конфликт в fle13112026\database.db — это рабочая база
    echo с данными. Оставьте свою версию:
    echo    git checkout --ours fle13112026/database.db
    echo    git add fle13112026/database.db
    echo    git pull
    echo Или просто запустите программу из GitHub Desktop.
    echo ============================================
    pause
    exit /b 1
)

echo.
echo ============================================
echo Готово! Изменения загружены.
echo Запускайте программу: start.py или output\start\start.exe
echo ============================================
pause
