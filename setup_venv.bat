@echo off
setlocal enabledelayedexpansion

:: ============================================================
:: Script: setup_agent_env.bat
:: Purpose: Create venv and install agent dependencies
:: Usage:   setup_agent_env.bat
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
    requests

:: 5. Install development tools
echo [INFO] Installing dev tools...
uv pip install ^
    pytest ^
    black ^
    ruff ^
    mypy

:: 6. Generate .env template (optional)
if not exist ".env" (
    echo [INFO] Creating .env template...
    echo # OpenAI Configuration > .env
    echo OPENAI_API_KEY=your_key_here >> .env
    echo OPENAI_BASE_URL=your_url_here >> .env
)

echo.
echo [SUCCESS] Environment setup complete!
echo.
echo Activate: .venv\Scripts\activate
echo Deactivate: deactivate

endlocal