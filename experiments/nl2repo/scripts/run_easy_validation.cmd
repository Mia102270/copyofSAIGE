@echo off
setlocal
python "%~dp0run_easy_validation.py" %*
exit /b %ERRORLEVEL%
