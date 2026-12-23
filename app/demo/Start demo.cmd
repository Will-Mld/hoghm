@echo off
title Hoghm demo
chcp 65001 >nul
python -X utf8 -B "%~dp0demo.py" %*
echo.
pause
