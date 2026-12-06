from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
from typing import Any

from ..config import settings
from .audit import log_activity


def _copy_dir_recursive(src: Path, dest: Path) -> int:
    if not src.exists():
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    count = 0
    for entry in src.iterdir():
        target = dest / entry.name
        if entry.is_dir():
            count += _copy_dir_recursive(entry, target)
        else:
            shutil.copy2(entry, target)
            count += 1
    return count


def run_off_device_backup(
    db: sqlite3.Connection,
    actor: dict[str, Any] | None = None,
    *,
    target_base_dir: str | None = None,
) -> dict[str, Any]:
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S-%fZ")
    base_dir = Path(target_base_dir or settings.backup_dir)
    snapshot_dir = base_dir / f"bpf-backup-{stamp}"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    db_backup_path = snapshot_dir / "tracker.sqlite"
    escaped = str(db_backup_path).replace("'", "''")
    db.execute(f"VACUUM INTO '{escaped}';")

    uploads_backup_dir = snapshot_dir / "uploads"
    files_copied = _copy_dir_recursive(Path(settings.upload_dir), uploads_backup_dir)

    manifest = {
        "createdAt": datetime.now(timezone.utc).isoformat(),
        "dbBackupPath": str(db_backup_path),
        "uploadsBackupDir": str(uploads_backup_dir),
        "filesCopied": files_copied,
    }
    (snapshot_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    log_activity(
        db,
        actor_user_id=actor["id"] if actor else None,
        actor_email=actor["email"] if actor else "backup-cron@bipolarfactory.com",
        actor_role=actor["role"] if actor else "system",
        entity_type="system",
        entity_id="backup",
        action="off_device_backup_created",
        new_value=f"{snapshot_dir} ({files_copied} files)",
    )
    return {"snapshotDir": str(snapshot_dir), **manifest}
