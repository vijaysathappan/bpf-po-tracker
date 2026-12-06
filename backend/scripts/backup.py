import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.db import close_db, open_database
from app.services.backup_service import run_off_device_backup

db = open_database(settings.db_path)
try:
    result = run_off_device_backup(db)
    print("[BPF Backup] Restorable snapshot created:", json.dumps(result))
finally:
    close_db()
