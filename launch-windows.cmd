@echo off
cd /d "%~dp0"
py -3 radius_studio.py
if errorlevel 1 pause
