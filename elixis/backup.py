"""Backup and restore functionality for Elixis data.

Manages backup creation, rotation, and restoration of .elixis/ data.
"""

import os
import copy
import re
import shutil
import tarfile
from datetime import datetime, timezone, timedelta
from enum import StrEnum
from pathlib import Path
from typing import List, Optional, Dict

_SAFE_NAME_RE = re.compile(r'^[a-zA-Z0-9_-]+$')


class BackupStatus(StrEnum):
    """Outcome of one ``create_backup()`` run (``backup_info["status"]``).

    Values are the exact strings returned to callers (and to the
    ``/api/backup`` HTTP response); ``BackupStatus`` is a ``str`` subclass so
    ``info["status"] == "success"`` keeps working.

    Legal transitions::

        IN_PROGRESS ──finish──► SUCCESS
             │──────skip────► SKIPPED   (no data directory)
             └──────fail────► FAILED    (archive removed from disk)

    IN_PROGRESS is internal and never returned; the three outcomes are
    terminal. ``FAILED`` always deletes the partial archive so that
    ``list_backups()`` / ``restore_backup()`` never see a failed backup.
    """

    IN_PROGRESS = "in_progress"
    SUCCESS = "success"
    SKIPPED = "skipped"
    FAILED = "failed"


TERMINAL_BACKUP_STATUSES = frozenset({BackupStatus.SUCCESS, BackupStatus.SKIPPED, BackupStatus.FAILED})


class IllegalBackupTransition(RuntimeError):
    """Raised when a backup outcome is written twice."""


def _settle(backup_info: Dict, status: BackupStatus, error: Optional[str] = None) -> Dict:
    """Move ``backup_info`` from IN_PROGRESS to a terminal ``status``."""
    if backup_info.get("status") != BackupStatus.IN_PROGRESS:
        raise IllegalBackupTransition(
            f"backup already settled as {backup_info.get('status')!r}; cannot move to {status!r}"
        )
    if status not in TERMINAL_BACKUP_STATUSES:
        raise IllegalBackupTransition(f"{status!r} is not a terminal backup status")
    backup_info["status"] = status
    backup_info["error"] = error
    return backup_info


def _finish_backup(backup_info: Dict) -> Dict:
    return _settle(backup_info, BackupStatus.SUCCESS)


def _skip_backup(backup_info: Dict, reason: str) -> Dict:
    return _settle(backup_info, BackupStatus.SKIPPED, reason)


def _fail_backup(backup_info: Dict, backup_path: Path, reason: str) -> Dict:
    """FAILED transition: record the reason and remove any partial archive."""
    try:
        backup_path.unlink(missing_ok=True)
    except OSError:
        pass
    return _settle(backup_info, BackupStatus.FAILED, reason)


# Backup configuration
BACKUP_RETENTION_DAYS = 30
BACKUP_DIR = ".backups"
MAX_BACKUP_SIZE_MB = 100


def get_backup_dir() -> Path:
    """Get backup directory path."""
    base_dir = Path(__file__).parent.parent
    configured = os.environ.get("ELIXIS_BACKUP_DIR")
    backup_dir = Path(configured) if configured else base_dir / BACKUP_DIR
    if not backup_dir.is_absolute():
        backup_dir = base_dir / backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)
    return backup_dir


def get_data_dir() -> Path:
    """Get data directory path."""
    base_dir = Path(__file__).parent.parent
    configured = os.environ.get("ELIXIS_DATA_DIR")
    data_dir = Path(configured) if configured else base_dir / ".elixis"
    if not data_dir.is_absolute():
        data_dir = base_dir / data_dir
    return data_dir


def create_backup() -> Dict:
    """Create a new backup of all Elixis data.

    Returns:
        Backup metadata dictionary
    """
    data_dir = get_data_dir()
    backup_dir = get_backup_dir()

    # Ensure backup directory exists
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_dir_resolved = backup_dir.resolve()

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    backup_name = f"elixis_backup_{timestamp}"
    backup_path = backup_dir / f"{backup_name}.tar.gz"

    backup_info = {
        "name": backup_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "path": str(backup_path),
        "size_bytes": 0,
        "files_backed_up": 0,
        "status": BackupStatus.IN_PROGRESS,
        "error": None,
    }

    try:
        if not data_dir.exists():
            return _skip_backup(backup_info, "No data directory found")

        # Create tar.gz archive
        with tarfile.open(backup_path, "w:gz") as tar:
            for item in data_dir.rglob("*"):
                try:
                    item_resolved = item.resolve()
                except OSError:
                    continue
                if item_resolved == backup_dir_resolved or backup_dir_resolved in item_resolved.parents:
                    continue
                if item.is_file():
                    arcname = Path(".elixis") / item.relative_to(data_dir)
                    tar.add(item, arcname=arcname)
                    backup_info["files_backed_up"] += 1

        # Get final size
        backup_info["size_bytes"] = backup_path.stat().st_size

        # Check size limit
        size_mb = backup_info["size_bytes"] / (1024 * 1024)
        if size_mb > MAX_BACKUP_SIZE_MB:
            return _fail_backup(
                backup_info, backup_path,
                f"Backup too large ({size_mb:.1f}MB > {MAX_BACKUP_SIZE_MB}MB)",
            )

    except Exception as e:
        return _fail_backup(backup_info, backup_path, str(e))

    return _finish_backup(backup_info)


def list_backups() -> List[Dict]:
    """List all available backups.

    Returns:
        List of backup metadata dictionaries
    """
    backup_dir = get_backup_dir()
    backups = []

    if not backup_dir.exists():
        return backups

    for backup_file in sorted(backup_dir.glob("elixis_backup_*.tar.gz"), reverse=True):
        try:
            stat = backup_file.stat()
            backups.append({
                "name": backup_file.stem.replace(".tar", ""),
                "timestamp": datetime.fromtimestamp(
                    stat.st_mtime, tz=timezone.utc
                ).isoformat(),
                "path": str(backup_file),
                "size_bytes": stat.st_size,
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
            })
        except OSError:
            continue

    return backups


def restore_backup(backup_name: str, force: bool = False) -> Dict:
    """Restore from a backup.

    Args:
        backup_name: Name of backup to restore (without extension)
        force: Skip confirmation safety check

    Returns:
        Restore result dictionary
    """
    # Validate backup_name: only safe characters allowed
    if not backup_name or not _SAFE_NAME_RE.match(backup_name):
        return {
            "success": False,
            "backup_name": backup_name,
            "files_restored": 0,
            "error": "Invalid backup name",
        }

    backup_dir = get_backup_dir()
    data_dir = get_data_dir()

    result = {
        "success": False,
        "backup_name": backup_name,
        "files_restored": 0,
        "error": None,
    }

    # Find backup file (path stays within backup_dir after validation)
    backup_path = backup_dir / f"{backup_name}.tar.gz"
    if not backup_path.exists():
        result["error"] = f"Backup not found: {backup_name}"
        return result

    try:
        # Validate archive members before touching existing data.
        with tarfile.open(backup_path, "r:gz") as tar:
            members = []
            for member in tar.getmembers():
                member_name = member.name.replace("\\", "/")
                parts = member_name.split("/")
                if member_name.startswith("/") or ".." in parts:
                    continue
                if not parts or parts[0] not in {".elixis", data_dir.name}:
                    continue
                if not (member.isfile() or member.isdir()):
                    continue
                target = (data_dir / Path(*parts[1:])).resolve()
                backup_resolved = backup_dir.resolve()
                if target == backup_resolved or backup_resolved in target.parents:
                    continue
                member = copy.copy(member)
                member.name = str(Path(data_dir.name, *parts[1:]))
                members.append(member)

            if not members:
                result["error"] = "Backup did not contain restorable .elixis data"
                return result

            # Tar bomb protection: check total uncompressed size
            total_size = sum(m.size for m in members if m.isfile())
            max_bytes = MAX_BACKUP_SIZE_MB * 1024 * 1024
            if total_size > max_bytes:
                result["error"] = f"Backup too large uncompressed ({total_size // (1024*1024)}MB > {MAX_BACKUP_SIZE_MB}MB)"
                return result

            # Create safety backup of current data unless forced
            if data_dir.exists() and not force:
                safety_backup = create_backup()
                if safety_backup["status"] != BackupStatus.SUCCESS:
                    result["error"] = "Failed to create safety backup"
                    return result
                result["safety_backup"] = safety_backup["name"]

            # Clear existing data only after the incoming archive is valid.
            if data_dir.exists():
                backup_resolved = backup_dir.resolve()
                if data_dir.resolve() in backup_resolved.parents:
                    def clear_except_backups(directory):
                        for item in directory.iterdir():
                            resolved = item.resolve()
                            if resolved == backup_resolved:
                                continue
                            if resolved in backup_resolved.parents and item.is_dir() and not item.is_symlink():
                                clear_except_backups(item)
                            elif item.is_dir() and not item.is_symlink():
                                shutil.rmtree(item)
                            else:
                                item.unlink()
                    clear_except_backups(data_dir)
                else:
                    shutil.rmtree(data_dir)

            extract_dir = data_dir.parent
            tar.extractall(path=extract_dir, members=members, filter="data")
            result["files_restored"] = sum(1 for m in members if m.isfile())

        result["success"] = True

    except Exception as e:
        result["error"] = str(e)

    return result


def cleanup_old_backups() -> Dict:
    """Remove backups older than retention period.

    Returns:
        Cleanup result dictionary
    """
    backup_dir = get_backup_dir()
    cutoff = datetime.now(timezone.utc) - timedelta(days=BACKUP_RETENTION_DAYS)

    result = {
        "backups_removed": 0,
        "bytes_freed": 0,
        "errors": [],
    }

    if not backup_dir.exists():
        return result

    for backup_file in backup_dir.glob("elixis_backup_*.tar.gz"):
        try:
            stat = backup_file.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)

            if mtime < cutoff:
                result["bytes_freed"] += stat.st_size
                backup_file.unlink()
                result["backups_removed"] += 1

        except OSError as e:
            result["errors"].append(f"Failed to remove {backup_file}: {e}")

    return result


def get_backup_status() -> Dict:
    """Get current backup status and statistics.

    Returns:
        Status dictionary
    """
    data_dir = get_data_dir()

    backups = list_backups()
    total_backup_size = sum(b["size_bytes"] for b in backups)

    status = {
        "backups_count": len(backups),
        "backups_total_size_mb": round(total_backup_size / (1024 * 1024), 2),
        "retention_days": BACKUP_RETENTION_DAYS,
        "latest_backup": backups[0] if backups else None,
        "data_dir_exists": data_dir.exists(),
    }

    if data_dir.exists():
        try:
            data_size = sum(f.stat().st_size for f in data_dir.rglob("*") if f.is_file())
            status["data_size_mb"] = round(data_size / (1024 * 1024), 2)
        except OSError:
            status["data_size_mb"] = None

    return status


# Auto-backup on shutdown flag
_auto_backup_enabled = True


def enable_auto_backup(enabled: bool = True):
    """Enable or disable automatic backup on shutdown."""
    global _auto_backup_enabled
    _auto_backup_enabled = enabled


def is_auto_backup_enabled() -> bool:
    """Check if auto-backup is enabled."""
    return _auto_backup_enabled


def auto_backup_if_enabled() -> Optional[Dict]:
    """Create backup if auto-backup is enabled.

    Returns:
        Backup info if created, None if disabled
    """
    if _auto_backup_enabled:
        return create_backup()
    return None
