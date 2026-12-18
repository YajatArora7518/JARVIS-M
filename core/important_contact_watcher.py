# core/important_contact_watcher.py
# High-Priority Contact Message Watcher & Deduplication Engine for JARVIS

import json
import hashlib
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Set

logger = logging.getLogger("JARVIS.ImportantContactWatcher")

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "important_contacts.json"
CONFIG_PATH = _DEFAULT_CONFIG_PATH

DEFAULT_IMPORTANT_CONTACTS = ["Papa", "Mumma", "Family", "Dad"]


def _active_contacts_path() -> Path:
    if CONFIG_PATH != _DEFAULT_CONFIG_PATH:
        return Path(CONFIG_PATH)
    from core.user_storage import profile_root, DEFAULT_PROFILE
    prof = profile_root()
    profile_cfg = prof / "config" / "important_contacts.json"
    if prof.name != DEFAULT_PROFILE or profile_cfg.exists():
        return profile_cfg
    return _DEFAULT_CONFIG_PATH


class ImportantContactWatcher:
    """Manages high-priority contact alerts with read-aloud confirmation and deduplication."""

    def __init__(self):
        self.contact_aliases: Dict[str, Any] = {}
        self.important_contacts: List[str] = self._load_contacts()
        self.seen_messages: Set[str] = set()

    def _load_contacts(self) -> List[str]:
        path = _active_contacts_path()
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.contact_aliases = data.get("contact_aliases", {})
                    return data.get("important_contacts", DEFAULT_IMPORTANT_CONTACTS)
            except Exception as e:
                logger.warning(f"Failed to load important contacts: {e}")
        self.contact_aliases = {}
        return DEFAULT_IMPORTANT_CONTACTS.copy()

    def _save_contacts(self) -> bool:
        try:
            path = _active_contacts_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            data['important_contacts'] = self.important_contacts
            temp = path.with_suffix('.json.tmp')
            temp.write_text(json.dumps(data, ensure_ascii=False, indent=4), encoding='utf-8')
            temp.replace(path)
            return True
        except Exception as e:
            logger.warning(f"Failed to save important contacts: {e}")
            return False

    def add_important_contact(self, name: str) -> Dict[str, Any]:
        c_name = name.strip()
        if c_name and c_name not in self.important_contacts:
            self.important_contacts.append(c_name)
            if not self._save_contacts():
                self.important_contacts.remove(c_name)
                return {'success': False, 'message': 'Contact save nahi hua; purani settings safe hain.'}
            return {"success": True, "message": f"'{c_name}' added to important contacts.", "contacts": self.important_contacts}
        return {"success": True, "message": f"'{c_name}' is already in important contacts.", "contacts": self.important_contacts}

    def remove_important_contact(self, name: str) -> Dict[str, Any]:
        c_name = name.strip()
        if c_name in self.important_contacts:
            previous = self.important_contacts.copy()
            self.important_contacts.remove(c_name)
            if not self._save_contacts():
                self.important_contacts = previous
                return {'success': False, 'message': 'Contact change save nahi hua; purani settings safe hain.'}
            return {"success": True, "message": f"'{c_name}' removed from important contacts.", "contacts": self.important_contacts}
        return {"success": False, "message": f"'{c_name}' was not found in important contacts.", "contacts": self.important_contacts}

    def is_important_contact(self, contact_name: str) -> bool:
        c_lower = (contact_name or "").strip().lower()
        if not c_lower:
            return False
        if any(imp.lower() in c_lower or c_lower in imp.lower() for imp in self.important_contacts):
            return True
        for key, info in getattr(self, "contact_aliases", {}).items():
            aliases = [a.lower() for a in info.get("aliases", [])] + [key.lower()]
            if c_lower in aliases or any(a in c_lower for a in aliases):
                return True
        return False

    def process_incoming_message(self, platform: str, contact: str, message_text: str, timestamp: str = "") -> Optional[Dict[str, Any]]:
        """
        Evaluates incoming message for important contact alert & deduplication.
        Returns prompt dictionary if genuine new message from important contact.
        """
        if not self.is_important_contact(contact):
            return None

        # Compute deduplication hash (platform, contact, message_text)
        msg_sig = f"{platform.lower()}:{contact.lower()}:{message_text.strip()}:{timestamp}"
        msg_hash = hashlib.sha256(msg_sig.encode("utf-8")).hexdigest()

        if msg_hash in self.seen_messages:
            logger.debug(f"[Watcher] Duplicate message suppressed for {contact}: {message_text[:20]}...")
            return None

        self.seen_messages.add(msg_hash)
        logger.info(f"[Watcher] Important contact message detected from '{contact}': {message_text}")

        prompt_str = f"Boss, {contact} ka message aaya hai. Padhun?"
        return {
            "platform": platform,
            "contact": contact,
            "message_text": message_text,
            "prompt": prompt_str,
            "requires_approval": True,
            "status": "IMPORTANT_MESSAGE_ALERT"
        }


default_important_watcher = ImportantContactWatcher()
