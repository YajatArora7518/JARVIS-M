"""Explicit, non-merging migration for the notes and personal-profile stores."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from core.user_storage import profile_root

SCHEMA = {"notes.json": ("notes", list), "personal_profile.json": ("fields", dict)}


def migrate(source, destination, schema=SCHEMA):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as work:
        stage = Path(work) / "memory"
        backup = stage / "migration-backup"
        backup.mkdir(parents=True)
        manifest = {}
        for name, (field, kind) in schema.items():
            path = source / name
            if not path.exists():
                continue
            payload = path.read_bytes()
            document = json.loads(payload)
            value = document.get(field) if isinstance(document, dict) and field else document
            if not isinstance(document, dict) or not isinstance(value, kind):
                raise ValueError(f"Invalid legacy schema for {name}")
            records = document[field] if field in {"notes", "fields", "states", "history", "workflows", "tasks", "receipts", "reminders"} else []
            if any(not isinstance(row, dict) for row in (records.values() if isinstance(records, dict) else records)):
                raise ValueError(f"Invalid record in {name}")
            for target in (backup / name, stage / name):
                target.write_bytes(payload)
                if target.read_bytes() != payload:
                    raise OSError("Migration verification failed")
            manifest[name] = hashlib.sha256(payload).hexdigest()
        if not manifest:
            return "EMPTY_SOURCE"
        receipt = "migration-manifest.json"
        if destination.exists():
            previous = destination / receipt
            if previous.exists() and json.loads(previous.read_text()) == manifest:
                return "ALREADY_MIGRATED"
            raise FileExistsError("Destination already contains state; refusing to merge")
        (stage / receipt).write_text(json.dumps(manifest, indent=2))
        os.rename(stage, destination)
    return "MIGRATED"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("legacy_memory", type=Path)
    parser.add_argument("--all-local-stores", action="store_true")
    args = parser.parse_args()
    root = profile_root()
    print("memory", migrate(args.legacy_memory, root / "memory"))
    if args.all_local_stores:
        groups = [
            ("academic/config", args.legacy_memory.parent / "config", {"college_schedule.json": ("timetable", dict), "college_intelligence.user.json": (None, dict)}),
            ("events", args.legacy_memory, {"execution_receipts.json": ("receipts", list), "reminders.json": ("reminders", list)}),
            ("workflow-runtime", args.legacy_memory, {"workflow_history.json": ("history", list), "workflow_states.json": ("states", dict)}),
            ("planning", args.legacy_memory.parent / "config", {"tasks.json": ("tasks", list), "workflows.json": ("workflows", list)}),
        ]
        for section, legacy, schema in groups:
            print(section, migrate(legacy, root / section, schema))
