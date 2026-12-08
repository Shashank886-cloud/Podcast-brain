@echo off
rem Double-click this file on Windows to open the Podcast Brain console.
title Podcast Brain
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
if errorlevel 1 pause
