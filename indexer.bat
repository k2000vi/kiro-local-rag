@echo off
setlocal
chcp 65001 >nul

cd /d "%~dp0"

if not exist ".env" (
    echo [Erreur] Fichier .env introuvable. Lancez d'abord installer.bat.
    pause
    exit /b 1
)

docker info >nul 2>&1
if errorlevel 1 (
    echo [Erreur] Docker Desktop ne semble pas demarre.
    pause
    exit /b 1
)

echo Verification de la pile Docker...
docker compose up -d --wait
if errorlevel 1 (
    echo [Erreur] Impossible de demarrer les conteneurs Docker.
    pause
    exit /b 1
)

echo.
echo Indexation des dossiers donnees\...
docker compose exec -T rag-api kiro-local-rag indexer %*
set "CODE_IDX=%ERRORLEVEL%"

echo.
if "%CODE_IDX%"=="0" (
    echo Indexation terminee. Vos corpus sont disponibles dans Kiro v4.0.
) else (
    echo Indexation terminee avec des erreurs ^(code %CODE_IDX%^).
)
pause
exit /b %CODE_IDX%
