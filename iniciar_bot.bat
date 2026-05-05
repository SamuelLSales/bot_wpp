@echo off
title Bot WPP - MT5

echo ========================================
echo   BOT WhatsApp → MT5  |  Iniciando...
echo ========================================

:: Verifica se o .env existe
if not exist "%~dp0.env" (
    echo ERRO: Arquivo .env nao encontrado!
    echo Copie o .env.example para .env e preencha as credenciais.
    pause
    exit /b 1
)

echo [1/2] Iniciando tunnel Cloudflare...
start "Cloudflare Tunnel" /min cmd /c "cloudflared tunnel --url http://localhost:5000"

:: Aguarda 3 segundos para o tunnel subir
timeout /t 3 /nobreak >nul

echo [2/2] Iniciando Bot...
cd /d "%~dp0"
call .venv\Scripts\activate.bat
python main.py

pause
