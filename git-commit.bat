@echo off
chcp 65001 >nul
echo ====================================
echo Git Commit Helper
echo ====================================
echo.

echo Current repository status:
git status
echo.

echo Adding all changes...
git add .
echo.

set /p "commit_message=Enter commit message: "

if "%commit_message%"=="" (
    echo Error: commit message cannot be empty!
    pause
    exit /b 1
)

echo.
echo Creating commit...
git commit -m "%commit_message%"

if errorlevel 1 (
    echo Error creating commit!
    pause
    exit /b 1
)

echo.
echo Pushing changes to remote...
git push

if errorlevel 1 (
    echo Error pushing changes!
    pause
    exit /b 1
)

echo.
echo ====================================
echo Done! Changes pushed successfully.
echo ====================================
pause
