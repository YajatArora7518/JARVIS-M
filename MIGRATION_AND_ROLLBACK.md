# J.A.R.V.I.S — MIGRATION AND ROLLBACK SPECIFICATION

**Date:** November 21, 2026  
**Document Version:** 1.0.0  
**Target Platform:** Windows 10 / Windows 11 (64-bit)  
**System Architecture:** Profile Migration, SHA-256 Manifest Verification & Disaster Recovery  

---

## 1. MIGRATION ARCHITECTURE & STRATEGY

To transition seamlessly from legacy repository-root storage to `%LOCALAPPDATA%\JARVIS\profiles\default\`, J.A.R.V.I.S implements an automated, non-destructive migration engine in `core/user_storage.py`.

```mermaid
flowchart TD
    Start["Startup / Profile Initialization"] --> CheckProfile["Check %LOCALAPPDATA%\\JARVIS\\profiles\\default\\"]
    CheckProfile -->|Exists & Verified| Ready["Mount Profile Storage"]
    CheckProfile -->|Missing / First Run| CheckLegacy["Scan Repo Root for Legacy Data"]
    
    CheckLegacy -->|Legacy Data Found| Migrate["Execute Atomic Migration"]
    CheckLegacy -->|No Legacy Data| Fresh["Initialize Fresh Default Profile"]
    
    Migrate --> CopyFiles["Copy Files to Profile Directory"]
    CopyFiles --> HashFiles["Generate SHA-256 Manifest"]
    HashFiles --> VerifyHash["Verify Destination Hashes Match Source"]
    
    VerifyHash -->|Verification Succeeded| WriteManifest["Write migration_manifest.json"]
    VerifyHash -->|Mismatch / Failure| Abort["Abort & Rollback: Leave Target Clean"]
    
    WriteManifest --> Ready
    Fresh --> Ready
```

---

## 2. VERIFIED MIGRATION PROTOCOL

### 2.1 Monitored Source Artifacts
The migration engine inspects the following paths in the repository root:
1. `memory/personal_profile.json` $\rightarrow$ `profiles/default/memory/personal_profile.json`
2. `notes/*.txt` or `memory/notes.json` $\rightarrow$ `profiles/default/memory/notes.json`
3. `memory/reminders.json` $\rightarrow$ `profiles/default/memory/reminders.json`
4. `memory/workflows.json` $\rightarrow$ `profiles/default/memory/workflows.json`
5. `memory/cybersecurity_state.json` $\rightarrow$ `profiles/default/memory/cybersecurity_state.json`

### 2.2 Integrity Verification (SHA-256)
Before any file is marked as migrated, the engine:
1. Calculates $\text{SHA-256}(S)$ for source file $S$.
2. Writes the file to target destination $D$.
3. Calculates $\text{SHA-256}(D)$ for destination file $D$.
4. Validates that $\text{SHA-256}(S) == \text{SHA-256}(D)$.
5. Records the hash pair in `profiles/default/migration_manifest.json`.

If any write fails or a checksum mismatch occurs:
- The destination file is immediately unlinked.
- The entire migration transaction is aborted.
- The original source files in the repository root remain completely intact.

---

## 3. ROLLBACK PROCEDURES & RECOVERY

### 3.1 Non-Destructive Source Guarantee
The migration engine **never deletes** the source files from the repository root during migration. Source files are preserved as an immutable recovery baseline.

### 3.2 Automated Fallback Trigger
If `%LOCALAPPDATA%` is read-only, full, or throws an OS `PermissionError`:
1. J.A.R.V.I.S logs an alert to `stderr`.
2. Storage automatically switches to in-memory transient storage or falls back to reading the existing repository root files in read-only mode.
3. No crash or hard exit is permitted.

### 3.3 Manual Disaster Recovery Runbook
If an end-user needs to reset their profile or revert a corrupted migration:

#### Step 1: Terminate J.A.R.V.I.S
```powershell
Stop-Process -Name "python" -ErrorAction SilentlyContinue
```

#### Step 2: Backup Existing User Profile
```powershell
$ProfileDir = "$env:LOCALAPPDATA\JARVIS\profiles\default"
$BackupDir = "$env:LOCALAPPDATA\JARVIS\backups\default_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
Copy-Item -Path $ProfileDir -Destination $BackupDir -Recurse
```

#### Step 3: Revert or Reset Profile
To revert to a clean state:
```powershell
Remove-Item -Path "$env:LOCALAPPDATA\JARVIS\profiles\default\migration_manifest.json" -Force
Remove-Item -Path "$env:LOCALAPPDATA\JARVIS\profiles\default\memory\*" -Recurse -Force
```

#### Step 4: Re-launch J.A.R.V.I.S
Starting the application will trigger a clean migration pass from the repo root baseline or invoke the Setup Wizard.

---

## 4. AUTOMATED TEST EVIDENCE

The migration protocol is rigorously validated by `tests/test_user_storage_migration.py`:
- `test_verified_migration_and_profile_isolation`: Verifies file migration, SHA-256 hash matching, and manifest creation.
- `test_invalid_records_leave_destination_absent`: Confirms atomic rollback when corrupted or unreadable records are encountered.
- `test_reject_path_as_profile`: Validates path traversal protection in profile identifier names.
- `test_second_profile_cannot_inherit_environment_or_legacy_provider`: Proves secondary profiles (`user_b`) never inherit default credentials.
