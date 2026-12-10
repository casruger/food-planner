@echo off
title Boodschappen-hulp
python "%~dp0server.py"
if errorlevel 1 pause
