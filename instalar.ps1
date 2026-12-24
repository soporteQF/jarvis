# ─────────────────────────────────────────────────────────────────────────────
#  Instalador de Jarvis para Windows 10/11
#  Uso: doble clic en instalar.bat (lo abre sin bloqueos de Windows y no se cierra solo)
#  No instala nada fuera de esta carpeta sin preguntarte antes.
# ─────────────────────────────────────────────────────────────────────────────
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
function Paso($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
function Bien($t) { Write-Host "    OK  $t" -ForegroundColor Green }
function Aviso($t) { Write-Host "    !   $t" -ForegroundColor Yellow }
function Preguntar($t) {
    if ($env:JARVIS_NO_PREGUNTAR) { Write-Host "    $t (s/n) -> n"; return $false }  # para pruebas automáticas
    (Read-Host "    $t (s/n)") -match '^(s|si|y|yes)$'
}
function Salir($codigo) {
    if (-not $env:JARVIS_DESDE_BAT) { Read-Host "`nPresiona Enter para cerrar" | Out-Null }
    exit $codigo
}
trap {
    Write-Host "`nERROR: $_" -ForegroundColor Red
    Write-Host "Copia este mensaje (o una captura) y mandamelo para arreglarlo." -ForegroundColor Yellow
    Salir 1
}

Paso "Buscando Python 3.12"
$py = $null
foreach ($v in @("3.12", "3.13", "3.11")) {
    try { & py "-$v" -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { $py = @("py", "-$v"); break } } catch {}
}
if (-not $py) {
    Aviso "No encontré Python 3.11-3.13."
    if (Preguntar "¿Lo instalo con winget (Python 3.12 oficial)?") {
        winget install -e --id Python.Python.3.12 --accept-package-agreements
        Write-Host "    Listo. Cierra esta ventana y vuelve a abrir instalar.bat" -ForegroundColor Yellow
    } else {
        Write-Host "    Instálalo desde https://www.python.org/downloads/ (marca 'Add to PATH') y vuelve a ejecutar esto."
    }
    Salir 1
}
Bien ("Python: " + (& $py[0] $py[1] --version))

Paso "Actualizaciones con un botón"
if (Test-Path ".git") {
    Bien "Jarvis ya se actualiza desde su ventana (Ajustes > Buscar actualización)"
} elseif (Preguntar "¿Dejo Jarvis listo para actualizarse con un botón? (usa Git y te pide entrar a GitHub una sola vez)") {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        if (Preguntar "Falta Git. ¿Lo instalo con winget (Git oficial)?") {
            winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements
            $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        }
    }
    if (Get-Command git -ErrorAction SilentlyContinue) {
        Write-Host "    Si se abre el navegador, entra con tu cuenta de GitHub y autoriza a Git." -ForegroundColor Cyan
        git init -q -b main
        git remote add origin https://github.com/soporteQF/jarvis.git
        git fetch -q origin main
        if ($LASTEXITCODE -eq 0) {
            git reset -q --hard origin/main
            git branch -q --set-upstream-to=origin/main main
            Bien "Listo: desde ahora actualizas con un botón en la ventana de Jarvis"
        } else {
            Remove-Item -Recurse -Force ".git"
            Aviso "No pude entrar a GitHub. Sigue funcionando igual; puedes intentarlo en la próxima instalación."
        }
    } else {
        Aviso "Sin Git sigues actualizando con el ZIP, como hasta ahora."
    }
}

Paso "Creando el entorno de Jarvis (.venv)"
if (-not (Test-Path ".venv")) { & $py[0] $py[1] -m venv .venv }
$pip = ".\.venv\Scripts\python.exe"
& $pip -m pip install --upgrade pip --quiet
Paso "Instalando Jarvis y sus librerías (unos minutos la primera vez)"
& $pip -m pip install -e . --quiet
if ($LASTEXITCODE -ne 0) { throw "Falló la instalación de librerías" }
Bien "Librerías instaladas"

Paso "Preparando tu configuración"
if (-not (Test-Path "config\jarvis.yaml")) { Copy-Item "config\jarvis.example.yaml" "config\jarvis.yaml"; Bien "Creé config\jarvis.yaml" } else { Bien "config\jarvis.yaml ya existe (no lo toqué)" }
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Bien "Creé .env (llaves opcionales)" }
# Actualiza la línea del oído si quedó la de la primera versión (sin tocar tus cambios).
$cfg = Get-Content "config\jarvis.yaml" -Raw -Encoding UTF8
$vieja = 'motor: whisper             # whisper (gratis, en tu PC) | groq (gratis en la nube, más rápido)'
if ($cfg.Contains($vieja)) {
    $cfg = $cfg.Replace($vieja, 'motor: auto                # auto: Groq si tienes GROQ_API_KEY (más rápido), si no Whisper en tu PC')
    [IO.File]::WriteAllText("$PSScriptRoot\config\jarvis.yaml", $cfg, (New-Object Text.UTF8Encoding $false))
    Bien "Oído actualizado a 'auto' (usa Groq si tienes la llave)"
}

Paso "Descargando modelos locales (Hey Jarvis, voz de respaldo y oído)"
& $pip -m jarvis descargar
if ($LASTEXITCODE -ne 0) { throw "Falló la descarga de modelos" }

Paso "Cerebro local (Ollama)"
$ollama = Get-Command ollama -ErrorAction SilentlyContinue
$conNube = (& $pip -c "from jarvis.config import cargar, llave; c=cargar().cerebro; print(int(c.motor != 'ollama' or bool(llave('GROQ_API_KEY')) or bool(llave('GEMINI_API_KEY'))))") -eq "1"
if ($conNube -and -not $ollama) {
    Bien "Ya tienes un cerebro en la nube; no hace falta Ollama"
} elseif (-not $ollama) {
    Aviso "Ollama no está instalado. Es el cerebro gratis y local de Jarvis."
    if (Preguntar "¿Lo instalo con winget (Ollama oficial)?") {
        winget install -e --id Ollama.Ollama --accept-package-agreements
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    } else {
        Write-Host ""
        Write-Host "    Sin Ollama, Jarvis puede pensar gratis en la nube con Groq:" -ForegroundColor Cyan
        Write-Host "      1. Entra a https://console.groq.com/keys (con tu cuenta de Google) y crea una llave."
        Write-Host "      2. Pégala en el archivo .env, en la línea GROQ_API_KEY=  (sin espacios) y guarda."
        Write-Host "      Jarvis la detecta solo; no hace falta tocar nada más."
        if (Preguntar "¿Abro el archivo .env en el Bloc de notas para pegarla ahora?") { Start-Process notepad.exe -ArgumentList "`"$PSScriptRoot\.env`"" }
    }
}
if ($ollama) {
    $motor, $modelo = (& $pip -c "from jarvis.config import cargar; c=cargar().cerebro; print(c.motor); print(c.modelo)") -split "`r?`n"
    if ($motor -eq "ollama") {
        if (Preguntar "¿Descargo el modelo $modelo para Ollama (varios GB)?") { ollama pull $modelo }
    } else { Bien "Usas el cerebro '$motor' en la nube; no hace falta modelo local" }
}

Paso "Acceso directo"
$icono = (& $pip -c "from jarvis.app.icono import guardar_ico; from jarvis.app.programa import ICONO_ICO; print(guardar_ico(ICONO_ICO))")
function Acceso($ruta) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($ruta)
    $s.TargetPath = "$PSScriptRoot\.venv\Scripts\pythonw.exe"
    $s.Arguments = "-m jarvis app"
    $s.WorkingDirectory = $PSScriptRoot
    $s.IconLocation = $icono
    $s.Description = "Jarvis, tu asistente de voz"
    $s.Save()
}
$escritorio = "$([Environment]::GetFolderPath('Desktop'))\Jarvis.lnk"
$menu = "$([Environment]::GetFolderPath('Programs'))\Jarvis.lnk"
if (Test-Path $escritorio) {
    Acceso $escritorio; Acceso $menu
    Bien "Acceso directo actualizado: ahora abre la ventana de Jarvis"
} elseif (Preguntar "¿Creo un acceso directo 'Jarvis' en tu escritorio y en el menú Inicio?") {
    Acceso $escritorio; Acceso $menu
    Bien "Acceso directo creado"
}

Paso "Revisión final"
& $pip -m jarvis doctor
Write-Host "`nListo. Abre Jarvis con el acceso directo (o Jarvis.bat) y di 'Jarvis'." -ForegroundColor Green
Salir 0
