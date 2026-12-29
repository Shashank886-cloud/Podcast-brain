@echo off
rem Opens Podcast Brain's own Google Flow window, to sign in once. Leave that window open while making thumbnails.
title Flow Login
set "PATH=%~dp0tools\node;%PATH%"
echo Opening the Google Flow window...
echo Sign in to Google there, open or create a Flow project, and leave that window open.
node "%USERPROFILE%\flow-mcp\dist\login.js"
if errorlevel 1 pause
