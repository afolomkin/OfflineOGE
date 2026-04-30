@echo off
chcp 65001 >nul
echo ====================================
echo Git Pull Helper
echo ====================================
echo.

echo Pulling changes from remote...
git pull

if errorlevel 1 (
    echo Error pulling changes!
    pause
    exit /b 1
)

echo.
echo ====================================
echo Done! Changes pulled successfully.
echo ====================================
pause