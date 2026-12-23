@echo off
cd /d "%~dp0.."
python -X utf8 -B -m unittest %*
