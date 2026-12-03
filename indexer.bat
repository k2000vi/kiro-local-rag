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
echo Synchronisation et indexation des dossiers donnees\...
if exist "donnees" (
    docker compose exec -T -u 0 rag-api sh -c "rm -rf /app/donnees/* /app/donnees/.[!.]* /app/donnees/..?* 2>/dev/null || true"
    docker compose cp "donnees/." rag-api:/app/donnees >nul
    if errorlevel 1 (
        echo [Erreur] Impossible de synchroniser le dossier donnees\ vers le conteneur.
        pause
        exit /b 1
    )
    docker compose exec -T -u 0 rag-api chown -R appuser:appuser /app/donnees
)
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
