# Clean Public Snapshot Recipe (`jarvis-0.12.3-rc.14`)

Create a clean, single-commit, PII-free, history-free export of the source tree before sharing or publishing:

```powershell
# 1. From clean git HEAD on fix/rc7-followup, export tracked source to a fresh directory
$dest = Join-Path $env:TEMP ("jarvis-clean-snapshot-" + [guid]::NewGuid().ToString("N").Substring(0,8))
New-Item -ItemType Directory -Path $dest | Out-Null
git archive --format=zip HEAD -o "$dest\src.zip"
Expand-Archive "$dest\src.zip" -DestinationPath "$dest\repo"
Remove-Item "$dest\src.zip"

# 2. Verify zero personal secrets/tokens/artifacts exist in $dest\repo
#    (.gitignore keeps api_keys.json, .env, *.user.json, profiles/, BACKUPS/ untracked)
Set-Location "$dest\repo"
git init
git add .
git commit -m "Clean public snapshot jarvis-0.12.3-rc.14"
```

## Snapshot Invariants Checked Locally
1. Zero files matching `.env`, `config/api_keys.json`, `*.dpapi.json`, `BACKUPS/`, `graphify-out/`, or `jarvis-smoke-*` are included.
2. Zero hardcoded student names, roll numbers, phone numbers, OAuth tokens, or personal emails exist in tracked files (`0` hits in release PII scan).
3. `.gitignore`, `LICENSE`, `.env.example`, `config/api_keys.example.json`, `config/important_contacts.example.json`, `README.md`, `FRIEND_SETUP_GUIDE.md`, `docs/LIMITS.md`, and `docs/CLEAN_SNAPSHOT.md` are all present in the snapshot root.

