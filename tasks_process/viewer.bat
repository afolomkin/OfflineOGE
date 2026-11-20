@echo off
cd /d "%~dp0"
py -3.13 viewer.py %*
if errorlevel 1 python viewer.py %*