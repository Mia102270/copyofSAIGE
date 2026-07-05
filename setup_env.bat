@echo off
setlocal enabledelayedexpansion

:: ============================================================
:: Script: setup_env.bat
:: Purpose: Create venv and install dependencies
:: Usage:   .\setup_env.bat
:: ============================================================

echo [INFO] Setting up Python virtual environment...

:: 1. Check uv installation
where uv >nul 2>&1
if errorlevel 1 (
    echo [ERROR] uv not found. Please install from https://github.com/astral-sh/uv
    exit /b 1
)

:: 2. Create virtual environment
if exist ".venv" (
    echo [INFO] .venv already exists, skipping creation.
) else (
    echo [INFO] Creating virtual environment...
    uv venv
)

:: 3. Upgrade pip
echo [INFO] Upgrading pip...
uv pip install --upgrade pip

:: 4. Install core agent dependencies
echo [INFO] Installing agent dependencies...
uv pip install ^
    langchain ^
    langchain-openai ^
    langchain-community ^
    langgraph ^
    pydantic ^
    python-dotenv ^
    httpx ^
    requests ^
    pyyaml ^

:: 5. Install development tools
echo [INFO] Installing dev tools...
uv pip install ^
    pytest ^
    black ^
    ruff ^
    mypy

echo.
echo [SUCCESS] Environment setup complete!
echo.
echo Activate: .venv\Scripts\activate
echo Deactivate: deactivate

endlocal