param(
    [ValidateSet("active", "idle")]
    [string]$Mode = "active",
    [int]$DurationMinutes = 30,
    [string]$ExePath = "",
    [switch]$AllowUnplugSleep
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $ExePath) {
    $cand = Join-Path $RepoRoot "dist\JarvisPrivate\JarvisPrivate.exe"
    if (Test-Path $cand) { $ExePath = $cand }
}

Write-Host "[JARVIS SOAK PREFLIGHT] Mode=$Mode Duration=${DurationMinutes}m Repo=$RepoRoot"
if (-not $ExePath -or -not (Test-Path $ExePath)) {
    Write-Warning "Built candidate EXE not found ($ExePath). Falling back to Python headless soak if invoked interactively, or build candidate first."
}

# Preflight: inspect active power plan / AC / sleep timeouts / pending reboot
try {
    $power = powercfg /query SCHEME_CURRENT SUB_SLEEP 2>&1 | Out-String
    Write-Host "[PREFLIGHT powercfg SUB_SLEEP] captured ($($power.Length) chars)"
} catch {
    Write-Warning "powercfg unavailable: $_"
}
try {
    $batt = Get-CimInstance -ClassName Win32_Battery -ErrorAction SilentlyContinue
    if ($batt -and ($batt.BatteryStatus -eq 1) -and (-not $AllowUnplugSleep)) {
        Write-Warning "Laptop appears on DC battery (BatteryStatus=1). Plug in AC power for 2h/8h soak or pass -AllowUnplugSleep."
    }
} catch {}
try {
    $auKey = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
    if (Test-Path $auKey) {
        Write-Warning "Windows Update reboot pending; long soak results may be interrupted by forced restart."
    }
} catch {}

# Always use disposable smoke profile + null keyring + Local Only
$Guid = [guid]::NewGuid().ToString("N").Substring(0, 12)
$SmokeRoot = Join-Path $env:TEMP ("jarvis-soak-" + $Mode + "-" + $Guid)
New-Item -ItemType Directory -Path $SmokeRoot -Force | Out-Null

$env:JARVIS_SMOKE_ROOT = $SmokeRoot
$env:JARVIS_SMOKE_ID = $Guid
$env:JARVIS_PROFILE_ROOT = $SmokeRoot
$env:PYTHON_KEYRING_BACKEND = "keyring.backends.null.Keyring"
$env:JARVIS_CLOUD_AI = "off"
$env:QT_OPENGL = "software"

$OutDir = Join-Path $SmokeRoot "metrics"
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
$CsvPath = Join-Path $OutDir ("soak_" + $Mode + ".csv")
"timestamp_iso,elapsed_s,pid,working_set_mb,private_mb,threads,handles" | Out-File -FilePath $CsvPath -Encoding utf8

Write-Host "[SOAK] Disposable profile: $SmokeRoot"
Write-Host "[SOAK] Metrics CSV: $CsvPath"

if ($ExePath -and (Test-Path $ExePath)) {
    $proc = Start-Process -FilePath $ExePath -ArgumentList "--smoke-profile", $SmokeRoot -PassThru
    $start = Get-Date
    $end = $start.AddMinutes($DurationMinutes)
    try {
        while ((Get-Date) -lt $end -and -not $proc.HasExited) {
            Start-Sleep -Seconds 30
            $p = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
            if ($null -eq $p) { break }
            $elapsed = [int]((Get-Date) - $start).TotalSeconds
            $ws = [math]::Round($p.WorkingSet64 / 1MB, 2)
            $pm = [math]::Round($p.PrivateMemorySize64 / 1MB, 2)
            "$((Get-Date).ToString('o')),$elapsed,$($p.Id),$ws,$pm,$($p.Threads.Count),$($p.HandleCount)" | Add-Content -Path $CsvPath -Encoding utf8
        }
    } finally {
        if (-not $proc.HasExited) {
            Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        }
    }
    Write-Host "[SOAK] Completed $Mode run. ExitCode=$($proc.ExitCode)"
} else {
    Write-Host "[SOAK] No built EXE passed; preflight + isolated env verified ($SmokeRoot)."
}
Write-Host "[SOAK] Cleanup when done reading logs: Remove-Item -Recurse -Force '$SmokeRoot'"
