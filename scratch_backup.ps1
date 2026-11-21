$ts = Get-Date -Format 'yyyyMMdd_HHmmss'
$dir = "BACKUPS\PRE_WHATSAPP_FINAL_FIX_$ts"
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$files = @(
    "actions\whatsapp.py",
    "actions\whatsapp_automation.py",
    "actions\windows_whatsapp_desktop_executor.py",
    "actions\open_app.py",
    "actions\web_registry.py",
    "actions\app_registry.py",
    "core\intent_router.py",
    "core\register_tools.py"
)
foreach ($f in $files) {
    if (Test-Path $f) {
        $dest = Join-Path $dir $f
        $parent = Split-Path $dest -Parent
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
        Copy-Item $f $dest -Force
        Write-Output "Backed up: $f"
    }
}
Write-Output "Backup dir: $dir"
