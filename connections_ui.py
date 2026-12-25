"""Account, AI and voice controls for the desktop application."""
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
)

from college_ui import CollegeOperation
from core.anika_voice import VoiceSettings, active_voice, saved_voice_settings, save_voice_settings


class ConnectionsDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.setWindowTitle("Connections")
        self.resize(560, 560)
        self.job = None
        outer_layout = QVBoxLayout(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        layout = QVBoxLayout(content)
        scroll.setWidget(content)
        outer_layout.addWidget(scroll)
        form = QFormLayout()
        self.google = self._label()
        self.whatsapp = self._label()
        self.android = self._label()
        self.providers = self._label()
        form.addRow("SNU COLLEGE GOOGLE", self.google)
        form.addRow("WhatsApp Desktop", self.whatsapp)
        form.addRow("Android", self.android)
        form.addRow("AI providers", self.providers)
        layout.addLayout(form)

        personal_google = QPushButton("PERSONAL GOOGLE")
        personal_google.clicked.connect(lambda: self._show_google_read_services("personal"))
        layout.addWidget(personal_google)

        college_gmail = QPushButton("SNU COLLEGE GOOGLE · Gmail")
        college_gmail.clicked.connect(self._show_college_gmail)
        layout.addWidget(college_gmail)

        college_calendar = QPushButton("Google Calendar")
        college_calendar.clicked.connect(self._show_google_calendar)
        layout.addWidget(college_calendar)

        college_drive = QPushButton("SNU COLLEGE GOOGLE · Drive")
        college_drive.clicked.connect(lambda: self._show_google_read_services("college"))
        layout.addWidget(college_drive)

        college = QPushButton("Manage college account && timetable")
        college.clicked.connect(owner._show_college_intelligence)
        layout.addWidget(college)

        accounts = QPushButton("Contacts, college ERP and phone setup")
        accounts.clicked.connect(self._show_accounts)
        layout.addWidget(accounts)

        chrome_profiles = QPushButton("Chrome profiles (explicit account selection)")
        chrome_profiles.clicked.connect(self._show_chrome_profiles)
        layout.addWidget(chrome_profiles)

        whatsapp = QPushButton("Open WhatsApp Desktop to sign in")
        whatsapp.clicked.connect(lambda: owner._dispatch_command("Open WhatsApp"))
        layout.addWidget(whatsapp)

        from actions.search_preferences import get_search_preferences
        self.chrome_only = QCheckBox("Use only Google in Chrome for web search")
        self.chrome_only.setChecked(get_search_preferences()["global"].get("chrome_google_only") is True)
        self.chrome_only.toggled.connect(self._save_chrome_preference)
        layout.addWidget(self.chrome_only)
        self.status = self._label()
        layout.addWidget(self.status)
        voice = QPushButton("JARVIS Voice")
        voice.clicked.connect(self._show_voice)
        layout.addWidget(voice)
        ai_mode = QPushButton("AI && Microphone Mode")
        ai_mode.clicked.connect(self._show_ai_mode)
        layout.addWidget(ai_mode)
        gemini = QPushButton("Replace Gemini API key…")
        gemini.clicked.connect(self._save_gemini_key)
        layout.addWidget(gemini)
        refresh = QPushButton("Refresh connection status")
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh)

    def _show_google_read_services(self, role):
        from datetime import datetime
        from core.connectors.google_connector import GoogleConnector
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.college_google import CollegeError
        personal = role == "personal"
        connector = GoogleConnector()
        college = get_college_intelligence() if not personal else None
        dialog = QDialog(self)
        dialog.setWindowTitle("PERSONAL GOOGLE" if personal else "SNU COLLEGE GOOGLE · Drive")
        layout = QVBoxLayout(dialog)
        picker = QComboBox(dialog)
        for label, kind in (("Gmail", "gmail"), ("Calendar", "calendar_read"), ("Drive", "drive"), ("Tasks", "tasks")):
            if personal or kind == "drive":
                picker.addItem(label, kind)
        layout.addWidget(picker)
        status = self._label()
        layout.addWidget(status)
        buttons = []
        job = None

        def refresh():
            kind = picker.currentData()
            try:
                if personal:
                    data = connector.personal_health(kind)
                else:
                    email = college.config()["email"]
                    data = {"email": email, "status": college.drive.authorization_status(email),
                            "last_sync": college.status().get("drive_last_sync")}
                when = datetime.fromtimestamp(data["last_sync"]).astimezone().strftime("%d %b %Y %H:%M %Z") if data.get("last_sync") else "No verified read"
                status.setText(f'{data["email"] or "Account not configured"} · {data["status"]}\nLast read: {when}')
            except CollegeError as exc:
                status.setText(str(exc))

        def complete(result):
            for control in [picker, *buttons]:
                control.setEnabled(True)
            refresh()
            data = result.get("data") or {}
            message = result.get("error") or data.get("status") or "Completed"
            if data.get("item_count") is not None:
                message += f' · {data["item_count"]} items in read-only sample'
            status.setText(status.text() + "\n" + message)

        def run(operation):
            nonlocal job
            if job is not None and job.isRunning():
                return
            kind = picker.currentData()
            for control in [picker, *buttons]:
                control.setEnabled(False)
            status.setText("Working. Complete Google consent in your browser if prompted.")
            job = CollegeOperation(lambda: operation(kind), dialog)
            job.completed.connect(complete)
            job.start()

        def import_client():
            path, _ = QFileDialog.getOpenFileName(dialog, "Select Google Desktop OAuth client JSON", "", "JSON (*.json)")
            if path:
                run(lambda kind: connector.configure_personal(path) if personal else college.configure_google_client(kind, path))

        operations = (
            ("Import OAuth client", import_client),
            ("Connect / reconnect", lambda: run(lambda kind: connector.connect("personal", kind=kind) if personal else college.connect(kind))),
            ("Verify read access", lambda: run(lambda kind: connector.verify_personal(kind) if personal else college.check_google_data(kind))),
            ("Disconnect", lambda: run(lambda kind: connector.disconnect_personal(kind) if personal else college.disconnect_google(kind))),
        )
        for label, action in operations:
            button = QPushButton(label, dialog)
            button.clicked.connect(action)
            buttons.append(button)
            layout.addWidget(button)
        picker.currentIndexChanged.connect(refresh)
        refresh()
        dialog.resize(480, 260)
        dialog.show()

    def _show_college_gmail(self):
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.college_google import CollegeError
        from agent.awareness.permissions import permission_manager
        from datetime import datetime
        import json

        service = get_college_intelligence()
        if hasattr(self, "_college_gmail_dialog"):
            self._college_gmail_dialog.show()
            self._college_gmail_dialog.raise_()
            self._refresh_college_gmail()
            return

        dialog = self._college_gmail_dialog = QDialog(self)
        dialog.setWindowTitle("Connections — College Gmail")
        dialog.resize(680, 560)
        layout = QVBoxLayout(dialog)

        self._gmail_auth_lbl = self._label()
        self._gmail_sync_lbl = self._label()
        self._gmail_diag_lbl = self._label()
        self._gmail_next_lbl = self._label()
        form = QFormLayout()
        form.addRow("Authorization status", self._gmail_auth_lbl)
        form.addRow("Last successful sync", self._gmail_sync_lbl)
        form.addRow("Diagnostic errors", self._gmail_diag_lbl)
        form.addRow("Next required action", self._gmail_next_lbl)
        layout.addLayout(form)

        self._gmail_monitoring_cb = QCheckBox("Enable background College Gmail monitoring (paused until authorized)")
        self._gmail_monitoring_cb.toggled.connect(self._toggle_gmail_monitoring)
        layout.addWidget(self._gmail_monitoring_cb)

        self._gmail_perm_cbs = {}
        perm_row = QHBoxLayout()
        for perm, text in (
            ("EMAIL_READ", "Gmail Read-Only"),
            ("CALENDAR_READ", "Calendar Read"),
            ("CALENDAR_WRITE", "Calendar Write"),
            ("DRIVE_READ", "Drive Metadata"),
        ):
            cb = QCheckBox(text)
            cb.setChecked(permission_manager.is_granted(perm))
            cb.toggled.connect(lambda checked, p=perm: self._toggle_google_permission(p, checked))
            self._gmail_perm_cbs[perm] = cb
            perm_row.addWidget(cb)
        layout.addLayout(perm_row)

        self._gmail_job = None
        btn_row_1 = QHBoxLayout()
        for label, cb in (
            ("Import Google OAuth client", self._import_gmail_oauth_client),
            ("Connect account", lambda: self._run_gmail_op(lambda: service.connect("gmail"))),
            ("Reconnect", lambda: self._run_gmail_op(lambda: service.connect("gmail"))),
            ("Disconnect account", lambda: self._confirm_gmail_op("Disconnect local College Gmail authorization?", lambda: service.disconnect_google("gmail"))),
        ):
            b = QPushButton(label)
            b.clicked.connect(cb)
            btn_row_1.addWidget(b)
        layout.addLayout(btn_row_1)

        btn_row_2 = QHBoxLayout()
        for label, cb in (
            ("Check mail", lambda: self._run_gmail_op(lambda: service.check_mail_summary(limit=10))),
            ("Verify read access", lambda: self._run_gmail_op(lambda: service.check_google_data("gmail"))),
            ("Refresh status", self._refresh_college_gmail),
            ("Google Cloud setup guide", self._show_gmail_oauth_guide),
        ):
            b = QPushButton(label)
            b.clicked.connect(cb)
            btn_row_2.addWidget(b)
        layout.addLayout(btn_row_2)

        self._gmail_output = QTextEdit()
        self._gmail_output.setReadOnly(True)
        layout.addWidget(self._gmail_output)

        dialog.show()
        self._refresh_college_gmail()

    def _run_gmail_op(self, operation):
        if getattr(self, "_gmail_job", None) and self._gmail_job.isRunning():
            return
        self._gmail_output.setPlainText("Running College Gmail operation…")
        self._gmail_job = CollegeOperation(operation, self._college_gmail_dialog)
        self._gmail_job.completed.connect(self._on_gmail_op_done)
        self._gmail_job.start()

    def _on_gmail_op_done(self, result):
        import json
        self._gmail_output.setPlainText(json.dumps(result, indent=2, ensure_ascii=False))
        self._refresh_college_gmail()
        self.refresh()

    def _confirm_gmail_op(self, prompt, operation):
        if QMessageBox.question(self._college_gmail_dialog, "Confirm College Gmail action", prompt) == QMessageBox.StandardButton.Yes:
            self._run_gmail_op(operation)

    def _import_gmail_oauth_client(self):
        from actions.college_intelligence import get_college_intelligence
        path, _ = QFileDialog.getOpenFileName(self._college_gmail_dialog, "Select Google Desktop OAuth client JSON", "", "JSON (*.json)")
        if path:
            self._run_gmail_op(lambda: get_college_intelligence().configure_google_client("gmail", path))

    def _toggle_google_permission(self, permission_name, checked):
        from agent.awareness.permissions import permission_manager
        if not permission_manager.set_permission(permission_name, bool(checked)):
            self._gmail_output.setPlainText(f"Could not persist permission {permission_name}.")
        self.refresh()

    def _toggle_gmail_monitoring(self, enabled):
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.college_google import CollegeError
        service = get_college_intelligence()
        try:
            if enabled:
                service.resume()
            else:
                service.pause()
                service.configure({"enabled": False})
        except CollegeError as exc:
            self._gmail_monitoring_cb.blockSignals(True)
            self._gmail_monitoring_cb.setChecked(False)
            self._gmail_monitoring_cb.blockSignals(False)
            self._gmail_output.setPlainText(f"Cannot enable monitoring until prerequisites pass: {exc}")
        self._refresh_college_gmail()

    def _show_gmail_oauth_guide(self):
        QMessageBox.information(
            self._college_gmail_dialog,
            "Google Cloud OAuth Desktop Setup (Read-Only)",
            "1. Open a Google Cloud project that you or your college are authorized to manage.\n"
            "2. Enable Gmail API and Google Calendar API in APIs & Services.\n"
            "3. Configure the OAuth consent screen and add your configured college account as a test user if required. Use gmail.readonly.\n"
            "4. Create OAuth Client ID -> Application type: Desktop app -> Download JSON.\n"
            "5. Click 'Import Google OAuth client' here and select the downloaded JSON file.\n"
            "6. Click 'Connect account' to approve OAuth consent in Chrome."
        )

    def _refresh_college_gmail(self):
        from actions.college_intelligence import get_college_intelligence
        from agent.awareness.permissions import permission_manager
        from datetime import datetime
        service = get_college_intelligence()
        st = service.status()
        cfg = st.get("configuration", {})
        email_addr = cfg.get("email") or "Not configured"
        auth = st.get("gmail_authorization", "UNKNOWN")
        self._gmail_auth_lbl.setText(f"{auth} (Account: {email_addr})")
        last_sync = max(st.get("last_sync") or 0, st.get("gmail_last_verified_read") or 0)
        if last_sync:
            self._gmail_sync_lbl.setText(datetime.fromtimestamp(last_sync).astimezone().strftime("%d %b %Y %H:%M %Z"))
        else:
            self._gmail_sync_lbl.setText("Never synced")
        errs = st.get("errors", [])[-3:]
        gap = st.get("monitoring_gap")
        diag_parts = ([f"Gap: {gap}"] if gap else []) + [f"{e.get('code')} ({e.get('at', '')})" for e in errs]
        self._gmail_diag_lbl.setText("; ".join(diag_parts) if diag_parts else "None recorded")
        next_map = {
            "COLLEGE_EMAIL_REQUIRED": "Set your SNU @snu.edu.in address in College Intelligence settings and click Save.",
            "OAUTH_CONFIGURATION_REQUIRED": "Click 'Import Google OAuth client' and choose your Google Desktop OAuth client JSON.",
            "OAUTH_CLIENT_DELETED": "The saved Google Desktop OAuth client was deleted in Google Cloud Console. Create & import a new Desktop OAuth JSON.",
            "OAUTH_TEST_USER_RESTRICTED": "Google denied access because this account is not registered under Audience -> Test users in Google Cloud Console.",
            "OAUTH_ORG_INTERNAL": "This Google Cloud OAuth app is Internal-only. Switch Audience to External (Testing) or use a personal Cloud project for Gmail.",
            "ADMIN_APPROVAL_REQUIRED": "SNU Google Workspace administrator approval is required for this scope/app.",
            "AUTHORIZATION_REQUIRED": "Click 'Connect account' and complete Google sign-in and consent in your browser.",
            "RECONNECT_ACCOUNT_REQUIRED": "Click 'Reconnect' and re-authorize access in your browser.",
            "ACCOUNT_MISMATCH": "Saved token belongs to another account; click 'Reconnect' with your college email.",
            "CREDENTIAL_STORAGE_UNAVAILABLE": "Check Windows Credential Manager access and click 'Reconnect'.",
            "AUTHORIZATION_SAVED": "Authorized. Enable background monitoring above or click 'Check mail'.",
        }
        if hasattr(self, "_gmail_next_lbl"):
            self._gmail_next_lbl.setText(next_map.get(auth, "Refresh status to inspect next step."))
        if hasattr(self, "_gmail_monitoring_cb"):
            self._gmail_monitoring_cb.blockSignals(True)
            self._gmail_monitoring_cb.setChecked(bool(cfg.get("enabled")) and not bool(st.get("paused", True)))
            self._gmail_monitoring_cb.blockSignals(False)
        for p, cb in getattr(self, "_gmail_perm_cbs", {}).items():
            cb.blockSignals(True)
            cb.setChecked(permission_manager.is_granted(p))
            cb.blockSignals(False)

    def _show_google_calendar(self):
        from actions.college_intelligence import get_college_intelligence
        import json
        service = get_college_intelligence()
        if not hasattr(self, "_google_cal_dialog"):
            dlg = self._google_cal_dialog = QDialog(self)
            dlg.setWindowTitle("Connections — Google Calendar")
            dlg.resize(620, 480)
            lay = QVBoxLayout(dlg)
            self._cal_next_lbl = self._label()
            lay.addWidget(self._cal_next_lbl)
            self._cal_job = None
            self._cal_out = QTextEdit()
            self._cal_out.setReadOnly(True)
            for label, fn in (
                ("Import Calendar Read OAuth client", lambda: self._import_cal_client("calendar_read")),
                ("Connect / reconnect Calendar (Read-Only)", lambda: self._run_cal_op(lambda: service.connect("calendar_read"))),
                ("Verify Calendar read access", lambda: self._run_cal_op(lambda: service.check_google_data("calendar_read"))),
                ("Fetch upcoming Calendar events", lambda: self._run_cal_op(lambda: service.fetch_calendar_events(days_ahead=7))),
                ("Suggest conflict-free study slots", lambda: self._run_cal_op(service.suggest_scheduling_slots)),
                ("Import Calendar Write OAuth client", lambda: self._import_cal_client("calendar")),
                ("Connect / reconnect Calendar (Separate Write Grant)", lambda: self._run_cal_op(lambda: service.connect("calendar"))),
                ("Disconnect Calendar read", lambda: self._disconnect_calendar("calendar_read")),
                ("Disconnect Calendar write", lambda: self._disconnect_calendar("calendar")),
            ):
                b = QPushButton(label)
                b.clicked.connect(fn)
                lay.addWidget(b)
            lay.addWidget(self._cal_out)
        self._google_cal_dialog.show()
        self._google_cal_dialog.raise_()
        self._refresh_calendar_status()
        self._cal_out.setPlainText(json.dumps(service.status(), indent=2, ensure_ascii=False))

    def _refresh_calendar_status(self):
        from actions.college_intelligence import get_college_intelligence
        from datetime import datetime

        st = get_college_intelligence().status()
        cal_read = st.get("calendar_read_authorization", "UNKNOWN")
        cal_write = st.get("calendar_authorization", "UNKNOWN")
        stamp = st.get("calendar_last_sync")
        last_read = datetime.fromtimestamp(stamp).astimezone().strftime("%d %b %Y %H:%M %Z") if stamp else "Never"
        self._cal_next_lbl.setText(f"Read {cal_read} · Write {cal_write}\nLast successful read {last_read}")

    def _disconnect_calendar(self, kind):
        from actions.college_intelligence import get_college_intelligence

        if QMessageBox.question(self._google_cal_dialog, "Disconnect Calendar",
                                "Remove this saved Calendar grant from JARVIS?") == QMessageBox.StandardButton.Yes:
            self._run_cal_op(lambda: get_college_intelligence().disconnect_google(kind))

    def _run_cal_op(self, op):
        if getattr(self, "_cal_job", None) and self._cal_job.isRunning():
            return
        self._cal_out.setPlainText("Running Google Calendar operation…")
        self._cal_job = CollegeOperation(op, self._google_cal_dialog)
        self._cal_job.completed.connect(lambda res: (
            self._cal_out.setPlainText(__import__("json").dumps(res, indent=2, ensure_ascii=False)),
            self._refresh_calendar_status(),
            self.refresh(),
        ))
        self._cal_job.start()

    def _import_cal_client(self, kind):
        from actions.college_intelligence import get_college_intelligence
        path, _ = QFileDialog.getOpenFileName(self._google_cal_dialog, f"Select OAuth Desktop client JSON ({kind})", "", "JSON (*.json)")
        if path:
            self._run_cal_op(lambda: get_college_intelligence().configure_google_client(kind, path))

    def _show_ai_mode(self):
        from core.profile_manager import get_profile_metadata, save_profile_metadata
        from core.ai_policy import is_cloud_ai_allowed
        from config import get_api_key
        meta = get_profile_metadata()
        hybrid = "Hybrid Gemini Live (Charon Voice)"
        current = hybrid if is_cloud_ai_allowed() else ("Basic offline" if meta.get("basic_mode") else "Local Ollama + Whisper")
        choices = [
            "Local Ollama + faster-whisper (100% Local)",
            f"{hybrid} + Ollama (requires your approval & API key)",
            "Basic Offline Mode (No Cloud AI)",
        ]
        default_idx = 1 if is_cloud_ai_allowed() else (2 if meta.get("basic_mode") else 0)
        choice, ok = QInputDialog.getItem(
            self,
            "AI & Voice Mode",
            f"Current mode: {current}\nGemini key stored: {'Yes' if get_api_key() else 'No'}\nSelect mode:",
            choices,
            default_idx,
            False,
        )
        if not ok or not choice:
            return
        if choice == choices[1]:
            if not get_api_key():
                QMessageBox.warning(self, "Gemini key required", "Please set your Gemini API key first before enabling cloud voice.")
                return
            if QMessageBox.question(
                self,
                "Confirm Cloud Voice & AI",
                "Enable Gemini Live (Charon voice) and cloud fallback for this profile?"
            ) != QMessageBox.StandardButton.Yes:
                return
            meta["ai_provider"] = "gemini"
            meta["basic_mode"] = False
        elif "Basic Offline" in choice:
            meta["ai_provider"] = "basic"
            meta["basic_mode"] = True
        else:
            meta["ai_provider"] = "local_ai"
            meta["basic_mode"] = False
        save_profile_metadata(meta)
        self.status.setText("AI mode updated. Restart JARVIS to apply the microphone route.")
        self.refresh()

    def _save_gemini_key(self):
        from core.gemini_credentials import (
            credential_source_status,
            replace_gemini_api_key,
            run_gemini_capability_check,
        )

        dlg = QDialog(self)
        dlg.setWindowTitle("Gemini API Key — Secure Credential Manager")
        dlg.resize(560, 400)
        lay = QVBoxLayout(dlg)

        src = credential_source_status()
        notes = [
            f"Storage backend: {src['keyring_backend']} (service: {src['vault_service']})",
            f"Active source: {src['active_source']} · Key stored in Credential Manager: {'Yes' if src['keyring_present'] else 'No'}",
        ]
        if src.get("env_differs_from_keyring"):
            notes.append("Note: GEMINI_API_KEY env var holds a different key (ignored while Credential Manager entry exists).")
        if src.get("plaintext_file_present"):
            notes.append("Security note: config/api_keys.json still contains a plaintext copy. New keys are saved ONLY in Windows Credential Manager.")
        info_lbl = QLabel("\n".join(notes))
        info_lbl.setTextFormat(Qt.TextFormat.PlainText)
        info_lbl.setWordWrap(True)
        lay.addWidget(info_lbl)

        input_row = QHBoxLayout()
        key_edit = QLineEdit(dlg)
        key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        key_edit.setPlaceholderText("Paste new Gemini API key (masked; validated before saving)")
        key_edit.setClearButtonEnabled(True)
        show_cb = QCheckBox("Show", dlg)
        show_cb.toggled.connect(
            lambda checked: key_edit.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        input_row.addWidget(key_edit, 1)
        input_row.addWidget(show_cb)
        lay.addLayout(input_row)

        policy_lbl = QLabel(
            "The new key is validated BEFORE replacing the current key. "
            "If validation fails, your existing working key is preserved untouched. "
            "JARVIS never rotates keys automatically or enables paid billing."
        )
        policy_lbl.setWordWrap(True)
        lay.addWidget(policy_lbl)

        out_box = QTextEdit(dlg)
        out_box.setReadOnly(True)
        out_box.setPlaceholderText("Validation and capability check results appear here (keys are always redacted).")
        lay.addWidget(out_box, 1)

        btn_row = QHBoxLayout()
        save_btn = QPushButton("Validate && Save Key", dlg)
        verify_btn = QPushButton("Verify Capabilities (6)", dlg)
        close_btn = QPushButton("Close", dlg)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(verify_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)
        close_btn.clicked.connect(dlg.close)

        state = {"job": None}

        def _set_busy(busy: bool) -> None:
            for w in (save_btn, verify_btn, key_edit, show_cb):
                w.setEnabled(not busy)

        def _on_save_clicked() -> None:
            candidate = key_edit.text().strip()
            if not candidate:
                out_box.setPlainText("Enter a Gemini API key first.")
                return
            if state["job"] and state["job"].isRunning():
                return
            _set_busy(True)
            out_box.setPlainText("Validating candidate key against Gemini before updating Credential Manager…")
            job = state["job"] = CollegeOperation(lambda: replace_gemini_api_key(candidate), dlg)

            def _done(result: dict) -> None:
                _set_busy(False)
                if not result.get("success"):
                    out_box.setPlainText("Validation request failed; existing key preserved.")
                    return
                data = result.get("data") or {}
                out_box.setPlainText(str(data.get("message") or "Done."))
                if data.get("saved"):
                    key_edit.clear()
                    show_cb.setChecked(False)
                    self.status.setText("Gemini key validated and saved securely in Windows Credential Manager.")
                    owner = self.parent()
                    if owner is not None and hasattr(owner, "_cached_gemini_key_present"):
                        owner._cached_gemini_key_present = True
                        if hasattr(owner, "_refresh_voice_ui_light"):
                            owner._refresh_voice_ui_light()
                    self.refresh()
                else:
                    self.status.setText("Previous Gemini key preserved (new key failed validation).")

            job.completed.connect(_done)
            job.start()

        def _on_verify_clicked() -> None:
            if state["job"] and state["job"].isRunning():
                return
            _set_busy(True)
            out_box.setPlainText("Checking Text, Streaming, JSON, Vision, Charon TTS, and Search Grounding…")
            job = state["job"] = CollegeOperation(run_gemini_capability_check, dlg)

            def _done(result: dict) -> None:
                _set_busy(False)
                if not result.get("success"):
                    out_box.setPlainText("Capability check failed to run.")
                    return
                data = result.get("data") or {}
                caps = data.get("capabilities") or {}
                if not caps:
                    out_box.setPlainText(str(data.get("error") or "No Gemini key configured."))
                    return
                lines = [f"Passed: {data.get('passed', 0)}/{data.get('total', len(caps))}"]
                for name, info in caps.items():
                    lines.append(f"- {name}: {info.get('status')} ({info.get('latency_ms', 0):.0f} ms) — {info.get('message', '')}")
                out_box.setPlainText("\n".join(lines))

            job.completed.connect(_done)
            job.start()

        save_btn.clicked.connect(_on_save_clicked)
        verify_btn.clicked.connect(_on_verify_clicked)
        dlg.exec()

    def _show_chrome_profiles(self):
        from actions.chrome_profile import (
            list_chrome_profiles,
            get_selected_chrome_profile,
            set_selected_chrome_profile,
            clear_selected_chrome_profile,
        )
        if not hasattr(self, "_chrome_profile_dialog"):
            dlg = self._chrome_profile_dialog = QDialog(self)
            dlg.setWindowTitle("Connections — Chrome Profiles")
            dlg.resize(620, 320)
            lay = QVBoxLayout(dlg)
            self._chrome_sel_lbl = self._label()
            lay.addWidget(self._chrome_sel_lbl)
            self._chrome_combo = QComboBox()
            lay.addWidget(self._chrome_combo)
            btn_row = QHBoxLayout()
            bind_btn = QPushButton("Bind selected Chrome profile to this JARVIS user")
            bind_btn.clicked.connect(self._bind_chrome_profile)
            clear_btn = QPushButton("Clear explicit selection")
            clear_btn.clicked.connect(lambda: (clear_selected_chrome_profile(), self._refresh_chrome_profiles()))
            refresh_btn = QPushButton("Refresh profiles")
            refresh_btn.clicked.connect(self._refresh_chrome_profiles)
            for b in (bind_btn, clear_btn, refresh_btn):
                btn_row.addWidget(b)
            lay.addLayout(btn_row)
        self._refresh_chrome_profiles()
        self._chrome_profile_dialog.show()
        self._chrome_profile_dialog.raise_()

    def _refresh_chrome_profiles(self):
        from actions.chrome_profile import list_chrome_profiles, get_selected_chrome_profile
        profiles = list_chrome_profiles()
        selected = get_selected_chrome_profile()
        self._chrome_combo.clear()
        for prof in profiles:
            label = f"{prof.get('display_name')} | dir={prof.get('dir_name')} | email={prof.get('account_email') or 'none'} | gaia_id={prof.get('gaia_id') or 'none'}"
            self._chrome_combo.addItem(label, prof)
        if selected.get("dir_name"):
            self._chrome_sel_lbl.setText(
                f"Active binding: dir={selected.get('dir_name')} | email={selected.get('account_email') or 'none'} | gaia_id={selected.get('gaia_id') or 'none'}"
            )
        else:
            self._chrome_sel_lbl.setText(
                "No explicit Chrome profile selected. Duplicate display names require explicit selection or stable email/directory/gaia_id."
            )

    def _bind_chrome_profile(self):
        from actions.chrome_profile import set_selected_chrome_profile
        prof = self._chrome_combo.currentData()
        if not isinstance(prof, dict):
            self._chrome_sel_lbl.setText("No Chrome profile discovered to bind.")
            return
        res = set_selected_chrome_profile(
            dir_name=prof.get("dir_name", ""),
            account_email=prof.get("account_email", ""),
            gaia_id=prof.get("gaia_id", ""),
        )
        if not res.get("success"):
            self._chrome_sel_lbl.setText(f"Selection failed: {res.get('error')}")
            return
        self._refresh_chrome_profiles()

    def _show_accounts(self):
        if hasattr(self, 'account_dialog'):
            self.account_dialog.show()
            return
        from actions import contact_directory as contacts
        from actions.college_erp import snu_erp_sync
        from actions.chrome_profile import check_service_session_health

        dialog = self.account_dialog = QDialog(self)
        dialog.setWindowTitle('Account and phone setup')
        layout = QVBoxLayout(dialog)
        self.account_status = self._label()
        self.account_status.setText('Choose a service to configure or check. For SNU ERP: open portal, complete SSO + MFA yourself, then click Check ERP sign-in.')
        self.account_job = None
        options = (
            ('Import Google Contacts OAuth client', self._configure_contacts),
            ('Connect / reconnect Google Contacts', lambda: self._run_account(lambda: {'contacts_synced': contacts.connect_google()})),
            ('Sync Google Contacts', lambda: self._run_account(lambda: {'contacts_synced': contacts.sync_google()})),
            ('Google Contacts permissions and last sync', lambda: self._run_account(contacts.google_connection_status)),
            ('Disconnect Google Contacts', lambda: self._confirm_account('Disconnect Google Contacts locally?', contacts.disconnect_google)),
            ('Open SNU ERP to sign in', lambda: self._run_account(snu_erp_sync.launch_portal_in_browser)),
            ('Check ERP sign-in', lambda: self._run_account(snu_erp_sync.check_erp_session)),
            ('Read ERP attendance', lambda: self._confirm_account('Read and save attendance from the signed-in college portal?', snu_erp_sync.sync_erp_data)),
            ('Check Instagram browser sign-in', lambda: self._run_account(lambda: check_service_session_health('instagram'))),
            ('Android pairing instructions', self._show_android_instructions),
        )
        for label, action in options:
            button = QPushButton(label)
            button.clicked.connect(action)
            layout.addWidget(button)
        layout.addWidget(self.account_status)
        dialog.show()

    def _run_account(self, operation):
        if self.account_job and self.account_job.isRunning():
            return
        self.account_status.setText('Checking…')
        self.account_job = CollegeOperation(operation, self.account_dialog)
        self.account_job.completed.connect(self._show_account_result)
        self.account_job.start()

    def _show_account_result(self, result):
        data = result.get('data') or {}
        fields = ('status', 'authenticated', 'reason', 'permission', 'last_sync', 'last_verified_sync', 'contacts_synced', 'message')
        summary = '\n'.join(f'{key.replace("_", " ").capitalize()} — {data[key]}' for key in fields if data.get(key) is not None)
        if data.get('reason') == 'SSO_LOGIN_REQUIRED':
            summary += '\nNext step — Complete SNU SSO + MFA in the opened prodweb.snu.in browser tab, then click Check ERP sign-in or Read ERP attendance.'
        elif data.get('reason') == 'CDP_INACTIVE':
            summary += "\nNext step — Click 'Open SNU ERP to sign in' to start the isolated browser session."
        if data.get('status') == 'OFFICIAL_VERIFIED':
            rows = data.get('attendance') or {}
            summary += '\n' + '\n'.join(
                f"{course} · {row['attended']}/{row['total']} · {row['percentage']}%"
                for course, row in sorted(rows.items()))
        self.account_status.setText(summary or result.get('error') or 'No verified result was returned.')

    def _configure_contacts(self):
        from actions.contact_directory import configure_google_client
        path, _ = QFileDialog.getOpenFileName(self, 'Select Google Desktop OAuth client JSON', '', 'JSON (*.json)')
        if path:
            self._run_account(lambda: configure_google_client(path))

    def _confirm_account(self, prompt, operation):
        if QMessageBox.question(self.account_dialog, 'Confirm account action', prompt) == QMessageBox.StandardButton.Yes:
            self._run_account(operation)

    def _show_android_instructions(self):
        QMessageBox.information(self.account_dialog, 'Android pairing',
            'Install Android SDK Platform-Tools if needed. On your phone, enable Developer options and USB debugging. '
            'Connect the phone by USB, unlock it, and approve this computer when prompted. For wireless pairing on supported devices, '
            'use Android Studio wireless pairing on the same trusted network. Refresh Connections after pairing. '
            'To disconnect, unplug the phone or remove the paired computer in Android settings. Phone voice chat requires a separate approved audio transport.')

    def _show_voice(self):
        if not hasattr(self, "voice_dialog"):
            self.voice_dialog = QDialog(self)
            self.voice_dialog.setWindowTitle("JARVIS Voice")
            self.voice_dialog.resize(620, 460)
            layout = QVBoxLayout(self.voice_dialog)
            form = QFormLayout()
            self.voice_selection = QComboBox()
            self.voice_selection.addItem("Original JARVIS Voice (Gemini Charon — Only Voice)", "original")
            self.voice_volume = QSpinBox()
            self.voice_volume.setRange(0, 100)
            self.voice_volume.setSuffix("%")
            form.addRow("Voice (fixed)", self.voice_selection)
            form.addRow("Charon output volume", self.voice_volume)
            layout.addLayout(form)
            self.voice_change_status = self._label()
            layout.addWidget(self.voice_change_status)
            controls = QHBoxLayout()
            save_btn = QPushButton("Save")
            save_btn.clicked.connect(self._save_voice)
            controls.addWidget(save_btn)
            layout.addLayout(controls)
            self.voice_summary = QTextEdit()
            self.voice_summary.setReadOnly(True)
            layout.addWidget(self.voice_summary)
            diagnostics = QHBoxLayout()
            for label, action in (
                ("Refresh diagnostics", self._refresh_voice),
                ("Test speaker", self._test_speaker),
                ("Stop speech", self._stop_voice),
            ):
                button = QPushButton(label)
                button.clicked.connect(action)
                diagnostics.addWidget(button)
            layout.addLayout(diagnostics)
            self.voice_job = None
        settings = saved_voice_settings()
        self.voice_selection.setCurrentIndex(max(0, self.voice_selection.findData(settings.voice)))
        self.voice_volume.setValue(settings.volume)
        self.voice_preview_path = ""
        from config import get_api_key
        from core.ai_policy import is_cloud_ai_allowed, is_explicit_local_only
        if is_explicit_local_only():
            status_text = "Charon voice is silent (Local Only mode blocks all outbound traffic). Replies are shown as text."
        elif not is_cloud_ai_allowed():
            status_text = "Charon voice is silent (Cloud AI off). Replies are shown as text; no fallback voice is used."
        elif not get_api_key("gemini_api_key"):
            status_text = "Charon selected, but Gemini API key is missing. Set your Gemini key first."
        else:
            status_text = "Gemini Charon voice is active (English / Hindi / Hinglish matching)."
        self.voice_change_status.setText(status_text)
        self.voice_dialog.show()
        self.voice_dialog.raise_()
        self._refresh_voice()

    def _save_voice(self):
        settings = VoiceSettings("original", "", self.voice_volume.value())
        try:
            saved = save_voice_settings(settings)
        except (OSError, ValueError):
            saved = False
        self.voice_change_status.setText(
            "Charon voice settings saved." if saved else "Voice settings could not be saved."
        )

    def _stop_voice(self):
        from core.tts_engine import get_tts_engine
        get_tts_engine().stop()
        self.voice_summary.setPlainText("Speech and local audio queue cleared.")

    def _refresh_voice(self):
        if self.voice_job and self.voice_job.isRunning():
            return
        self.voice_summary.setPlainText("Checking audio and voice routing…")
        self.voice_job = CollegeOperation(self._voice_status, self.voice_dialog)
        self.voice_job.completed.connect(self._render_voice)
        self.voice_job.start()

    def _render_voice(self, result):
        self.voice_summary.setPlainText(result["data"] if result["success"] else "Audio device diagnostics failed.")

    def _test_speaker(self):
        from core.tts_engine import get_tts_engine
        queued = get_tts_engine().speak("JARVIS Charon speaker test.", source="diagnostics")
        self.voice_summary.setPlainText("Speaker test queued (Charon). Refresh for playback status." if queued else "Speaker test could not be queued.")

    @staticmethod
    def _voice_status():
        import sounddevice as sd
        from config import get_api_key, get_runtime_config
        from core.ai_policy import charon_reply_selected, is_cloud_ai_allowed, is_explicit_local_only
        from core.tts_engine import get_tts_engine
        settings = get_runtime_config()
        route = get_tts_engine().diagnostics()
        devices = list(sd.query_devices())
        default_input, default_output = sd.default.device

        def name(index):
            return devices[index]["name"] if 0 <= index < len(devices) else "Unavailable"

        microphones = ", ".join(dict.fromkeys(d["name"] for d in devices if d["max_input_channels"])) or "None"
        outputs = ", ".join(dict.fromkeys(d["name"] for d in devices if d["max_output_channels"])) or "None"
        if is_explicit_local_only():
            mode = "Charon silent — Local Only blocks outbound voice (no fallback voice)"
        elif not is_cloud_ai_allowed() and not charon_reply_selected():
            mode = "Charon silent — Cloud AI off (no fallback voice)"
        elif get_api_key():
            mode = "Gemini Live Charon Active (EN/HI/Hinglish matching)"
        else:
            mode = "Charon silent — Gemini API key missing (no fallback voice)"
        voice_status = [
            f"Configured voice: {settings.get('voice_name', 'Charon')} ({settings.get('live_model', 'models/gemini-2.5-flash-native-audio-latest')})",
            f"Voice route status: {mode}",
        ]
        return "\n".join([
            *voice_status,
            f"Default microphone: {name(default_input)}",
            f"Default speaker: {name(default_output)}",
            f"Output state: {route['state']} · queued replies: {route['pending_replies']}",
            f"Last output: {route['provider'] or 'None'} · {route['format'] or 'No PCM format recorded'}",
            f"Generation error: {route['generation_error'] or 'None recorded'}",
            f"Playback error: {route['playback_error'] or 'None recorded'}",
            f"Microphones: {microphones}", f"Speakers: {outputs}",
        ])

    @staticmethod
    def _label():
        label = QLabel("Waiting for status")
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _save_chrome_preference(self, enabled):
        from actions.search_preferences import get_search_preferences, update_search_preferences
        try:
            update_search_preferences(global_settings={"chrome_google_only": enabled})
        except OSError:
            prior = get_search_preferences()["global"].get("chrome_google_only") is True
            self.chrome_only.blockSignals(True)
            self.chrome_only.setChecked(prior)
            self.chrome_only.blockSignals(False)
            self.status.setText("Couldn't save the browser preference.")
        else:
            self.status.setText("Search preference saved.")

    @staticmethod
    def _read_status():
        from actions.college_intelligence import get_college_intelligence
        from actions.mobile_pc_gateway import android_device_manager
        from actions.windows_whatsapp_desktop_executor import is_whatsapp_installed_or_running
        from agent.awareness.college_google import CollegeError
        from config import get_api_key
        from core.ai_policy import is_cloud_ai_allowed
        from core.hermes_planner import installed_python
        from core.ollama_provider import check_ollama_health

        grant = {
            "COLLEGE_EMAIL_REQUIRED": "College email required",
            "OAUTH_CONFIGURATION_REQUIRED": "OAuth client configuration required",
            "AUTHORIZATION_REQUIRED": "Sign-in and consent required",
            "AUTHORIZATION_SAVED": "Authorization saved",
            "ACCOUNT_MISMATCH": "Saved account does not match the college email",
            "RECONNECT_ACCOUNT_REQUIRED": "Reconnect required",
            "CREDENTIAL_STORAGE_UNAVAILABLE": "Saved authorization cannot be read",
        }
        try:
            college = get_college_intelligence().status()
            gmail = grant.get(college['gmail_authorization'], "Status unavailable")
            calendar = grant.get(college.get('calendar_read_authorization'), "Status unavailable")
            calendar_write = grant.get(college['calendar_authorization'], "Status unavailable")
            drive = grant.get(college.get('drive_authorization'), "Status unavailable")
            google = f"Gmail · {gmail}\nCalendar read · {calendar}\nCalendar write · {calendar_write}\nDrive metadata · {drive}"
            from datetime import datetime
            for field, label in (('last_sync','Last mailbox sync'), ('calendar_last_sync','Last calendar read'), ('drive_last_sync','Last Drive read')):
                if college.get(field):
                    stamp = datetime.fromtimestamp(college[field]).astimezone().strftime('%d %b %Y %H:%M %Z')
                    google += f"\n{label} · {stamp}"
            if college.get("monitoring_gap"):
                google += f"\n{college['monitoring_gap']}"
        except (CollegeError, OSError, ValueError, TypeError):
            google = "College connection status unavailable"

        installed, running, _ = is_whatsapp_installed_or_running()
        whatsapp = "Running" if running else "Installed" if installed else "Unavailable"
        if installed or running:
            whatsapp += " · Sign-in status unverified"

        if not android_device_manager.get_adb_path():
            android = "Android Debug Bridge unavailable"
        else:
            devices = android_device_manager.discover_devices()
            if any(device.state == "CONNECTED" for device in devices.values()):
                android = "Device connected · SMS and calling require live verification"
            elif any(device.state == "UNAUTHORIZED" for device in devices.values()):
                android = "Approve this computer on your phone"
            else:
                android = "No authorized phone detected"
        health = check_ollama_health()
        ollama = f"Ollama · {', '.join(health['models'])}" if health['ready'] else f"Ollama · {health['status']}"
        try:
            installed_python()
            hermes = "Hermes · runtime detected"
        except (OSError, KeyError, ValueError):
            hermes = "Hermes · runtime unavailable"
        gemini = ("Gemini · key available" if get_api_key() else "Gemini · key required") if is_cloud_ai_allowed() else "Gemini · cloud AI off"
        return google, whatsapp, android, "\n".join((ollama, hermes, gemini))

    def refresh(self):
        if self.job is not None and self.job.isRunning():
            return
        self.status.setText("Checking connections…")
        self.job = CollegeOperation(self._read_status, self)
        self.job.completed.connect(self._show_status)
        self.job.start()

    def _show_status(self, result):
        if not result["success"]:
            self.status.setText("Connection status unavailable. Refresh to try again.")
            return
        google, whatsapp, android, providers = result["data"]
        self.google.setText(google)
        self.whatsapp.setText(whatsapp)
        self.android.setText(android)
        self.providers.setText(providers)
        self.status.clear()
