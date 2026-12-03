@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul

cd /d "%~dp0"

set "INTERACTIF=1"
for %%A in (%*) do (
    if /i "%%~A"=="--non-interactif" set "INTERACTIF=0"
)

echo.
echo kiro-local-rag : assistant d'installation locale
echo.

where docker >nul 2>&1
if errorlevel 1 (
    echo [Erreur] Docker n'est pas installe ou absent du PATH.
    echo Installez Docker Desktop puis relancez installer.bat.
    if "%INTERACTIF%"=="1" pause
    exit /b 1
)

docker info >nul 2>&1
if errorlevel 1 (
    echo [Erreur] Docker Desktop ne semble pas demarre.
    echo Lancez Docker Desktop, attendez qu'il soit pret, puis relancez installer.bat.
    if "%INTERACTIF%"=="1" pause
    exit /b 1
)

echo [1/5] Analyse du materiel local...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\detect_host.ps1" "%~dp0.sonde_materiel.json"
if errorlevel 1 (
    echo [Avertissement] Sonde materielle incomplete, utilisation des valeurs par defaut.
)

echo [2/5] Construction de l'image kiro-local-rag-api...
docker build -f Dockerfile.rag-api -t kiro-local-rag-api:latest .
if errorlevel 1 (
    if exist ".sonde_materiel.json" del /f /q ".sonde_materiel.json" >nul 2>&1
    echo [Erreur] Echec de la construction de l'image Docker.
    if "%INTERACTIF%"=="1" pause
    exit /b 1
)

echo [3/5] Configuration du profil optimal et generation de .env...
set "OPT_TTY=-it"
if "%INTERACTIF%"=="0" set "OPT_TTY="

docker run --rm %OPT_TTY% ^
    --add-host=host.docker.internal:host-gateway ^
    -v "%CD%:/work" ^
    kiro-local-rag-api:latest ^
    kiro-local-rag setup --sonde /work/.sonde_materiel.json --sortie-env /work/.env %*
set "CODE_SETUP=%ERRORLEVEL%"

if exist ".sonde_materiel.json" del /f /q ".sonde_materiel.json" >nul 2>&1

if not "%CODE_SETUP%"=="0" (
    echo.
    echo Installation interrompue avant le demarrage des services.
    if "%INTERACTIF%"=="1" pause
    exit /b %CODE_SETUP%
)

echo.
echo [4/5] Demarrage de PostgreSQL (pgvector), Ollama et l'API RAG...
docker compose up -d --build --wait --remove-orphans
if errorlevel 1 (
    echo [Erreur] Echec du demarrage de la pile Docker Compose.
    if "%INTERACTIF%"=="1" pause
    exit /b 1
)

echo.
echo [5/5] Telechargement des modeles manquants et indexation initiale...
docker compose exec -T rag-api kiro-local-rag pull-modeles
if errorlevel 1 (
    echo [Erreur] Echec du telechargement des modeles Ollama.
    if "%INTERACTIF%"=="1" pause
    exit /b 1
)

docker compose exec -T rag-api kiro-local-rag indexer
if errorlevel 1 (
    echo [Avertissement] L'indexation a signale une erreur (verifiez les messages ci-dessus).
)

echo.
echo Installation terminee.
echo URL a renseigner dans Kiro v4.0 (connecteur LM Studio) : http://127.0.0.1:11435
echo Pour reindexer apres ajout de fichiers dans donnees\ : lancez indexer.bat
echo.
if "%INTERACTIF%"=="1" pause
exit /b 0
