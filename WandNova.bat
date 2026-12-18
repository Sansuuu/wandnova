@echo off
title WandNova
cd /d "%~dp0"
python gui.py
if errorlevel 1 pause
