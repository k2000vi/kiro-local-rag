param(
    [Parameter(Mandatory = $true)]
    [string]$SortieJson
)

$ErrorActionPreference = "SilentlyContinue"

$arch = if ($env:PROCESSOR_ARCHITECTURE) { $env:PROCESSOR_ARCHITECTURE.ToLower() } else { "x86_64" }
if ($arch -eq "amd64") { $arch = "x86_64" }

$coeursPhysiques = 4
$coeursLogiques = 4
$procs = Get-CimInstance Win32_Processor
if ($procs) {
    $sumPhys = ($procs | Measure-Object -Property NumberOfCores -Sum).Sum
    $sumLog = ($procs | Measure-Object -Property NumberOfLogicalProcessors -Sum).Sum
    if ($sumPhys -gt 0) { $coeursPhysiques = [int]$sumPhys }
    if ($sumLog -gt 0) { $coeursLogiques = [int]$sumLog }
}

$ramTotaleGo = 16.0
$cs = Get-CimInstance Win32_ComputerSystem
if ($cs -and $cs.TotalPhysicalMemory -gt 0) {
    $ramTotaleGo = [math]::Round(($cs.TotalPhysicalMemory / 1GB), 1)
}

$ramDockerGo = $null
$dockerMemRaw = docker info --format "{{.MemTotal}}" 2>$null
if ($dockerMemRaw -and ($dockerMemRaw -match '^\d+$')) {
    $ramDockerGo = [math]::Round(([double]$dockerMemRaw / 1GB), 1)
}

$gpuNvidia = $false
$gpuNom = ""
$gpuVramGo = 0.0
$smiCmd = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smiCmd) {
    $lignesGpu = & nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null
    foreach ($ligne in $lignesGpu) {
        $parties = $ligne -split ","
        if ($parties.Count -ge 2) {
            $vramMib = 0.0
            $okVram = [double]::TryParse(
                $parties[1].Trim(),
                [System.Globalization.NumberStyles]::Float,
                [System.Globalization.CultureInfo]::InvariantCulture,
                [ref]$vramMib
            )
            if ($okVram) {
                $vramGo = [math]::Round(($vramMib / 1024.0), 1)
                if ($vramGo -gt $gpuVramGo) {
                    $gpuNvidia = $true
                    $gpuNom = $parties[0].Trim()
                    $gpuVramGo = $vramGo
                }
            }
        }
    }
}

$dockerGpuDispo = $false
if ($gpuNvidia) {
    $runtimes = docker info --format "{{json .Runtimes}}" 2>$null
    if ($runtimes -and ($runtimes -match "nvidia")) {
        $dockerGpuDispo = $true
    } else {
        $wslCmd = Get-Command wsl -ErrorAction SilentlyContinue
        if ($wslCmd) {
            & wsl -e sh -c "command -v nvidia-smi >/dev/null 2>&1" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $dockerGpuDispo = $true
            }
        }
    }
}

$ollamaNatif = $false
$modelesNatifs = @()
try {
    $tags = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 -ErrorAction Stop
    $ollamaNatif = $true
    if ($tags -and $tags.models) {
        foreach ($m in $tags.models) {
            if ($m.name) { $modelesNatifs += [string]$m.name }
        }
    }
} catch {
    $ollamaNatif = $false
}

$resultat = [ordered]@{
    os_nom                        = "windows"
    architecture                  = $arch
    coeurs_physiques              = $coeursPhysiques
    coeurs_logiques               = $coeursLogiques
    ram_totale_go                 = $ramTotaleGo
    ram_docker_go                 = $ramDockerGo
    gpu_nvidia                    = $gpuNvidia
    gpu_nom                       = $gpuNom
    gpu_vram_go                   = $gpuVramGo
    docker_gpu_disponible         = $dockerGpuDispo
    ollama_natif_detecte          = $ollamaNatif
    ollama_natif_joignable_docker = $false
    modeles_natifs                = $modelesNatifs
}

$json = $resultat | ConvertTo-Json -Depth 4
$encodage = New-Object System.Text.UTF8Encoding($false)
$cheminAbsolu = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($SortieJson)
[System.IO.File]::WriteAllText($cheminAbsolu, $json, $encodage)
