"""Write-ahead journal for reversible, machine-bound background component changes."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

from .catalog import selection


def _save(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            json.dump(data, out, ensure_ascii=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        # Windows readers and virus scanners can briefly hold the destination open.
        for attempt in range(11):
            try:
                os.replace(temporary, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 10:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        temporary.unlink(missing_ok=True)


def load_journal(system, path):
    path = Path(path)
    if path.resolve().parent != system.journal_dir.resolve() or path.suffix != ".json":
        raise ValueError("Select a journal from this installation's Recovery folder.")
    with path.open(encoding="utf-8-sig") as src:
        data = json.load(src)
    if (not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("changes"), list)
            or (data.get("machine"), data.get("account")) != system.identity):
        raise ValueError("This journal belongs to a different Windows installation or account, or is invalid.")
    return data


def apply(system, mode, preview, stop, report):
    if not preview:
        raise ValueError("No changes selected.")
    with system.exclusive():
        inventory = system.inventory()
        requested = {item.key for item in preview}
        current = selection(inventory.items, mode, requested)
        by_key = {item.key: item for item in current}
        if any(item.key not in by_key or (item.before, item.target) !=
               (by_key[item.key].before, by_key[item.key].target) for item in preview):
            raise ValueError("The inventory has changed. Analyze this PC again.")
        # A new dependent must never be implicitly included in an older preview.
        allowed_now = selection(inventory.items, "Choose Your Own", requested)
        if {item.key for item in allowed_now} != requested:
            raise ValueError("Dependencies have changed. Analyze this PC again.")
        folder = system.journal_dir
        folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        path = folder / f"{now:%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:12]}.json"
        data = {"format": 1, "machine": inventory.machine, "account": inventory.account,
                "date": now.isoformat(), "mode": mode,
                "changes": [{"kind": i.kind, "name": i.name, "before": i.before, "after": i.target,
                             "state": "planned"} for i in allowed_now]}
        _save(path, data)
        if load_journal(system, path) != data:
            raise OSError("The recovery journal could not be verified.")
        report(f"Recovery journal: {path}")
        for entry in data["changes"]:
            if stop.is_set():
                report("Stopped by user. Remaining entries were left unchanged.")
                break
            kind, name = entry["kind"], entry["name"]
            try:
                if system.read(kind, name) != entry["before"]:
                    raise ValueError("Current value changed since analysis.")
                entry["state"] = "pending"
                _save(path, data)
                system.write(kind, name, entry["after"])
                if system.read(kind, name) != entry["after"]:
                    raise OSError("Windows did not confirm the requested value.")
                entry["state"] = "applied"
                report(f"Changed {kind}: {name}")
                if kind == "Privacy":
                    report(system.diagnostic_status())
            except Exception as exc:
                entry["error"] = str(exc)
                report(f"Stopped at {name}: {exc}. Review this journal before retrying.")
                _save(path, data)
                break
            _save(path, data)
        return path, data


def undo(system, path, stop, report, dry=False):
    with system.exclusive():
        data = load_journal(system, path)
        for entry in reversed(data["changes"]):
            if stop.is_set():
                report("Undo interrupted. Run it again to continue.")
                break
            if entry["state"] not in ("pending", "applied"):
                continue
            kind, name = entry["kind"], entry["name"]
            try:
                value = system.read(kind, name)
                if value != entry["before"]:
                    if value != entry["after"]:
                        raise ValueError("Current value conflicts with the journal.")
                    if dry:
                        report(f"Would restore {name}")
                        continue
                    system.write(kind, name, entry["before"])
                    if system.read(kind, name) != entry["before"]:
                        raise OSError("Windows did not confirm the original value.")
                if not dry:
                    entry["state"] = "restored"
                    entry.pop("error", None)
                    _save(Path(path), data)
                report(f"Original value verified: {name}")
            except Exception as exc:
                report(f"Undo stopped at {name}: {exc}")
                if not dry:
                    entry["error"] = str(exc)
                    _save(Path(path), data)
                break
        return data


def summary(data):
    entries = data["changes"]
    counts = {key: sum(e["state"] == key for e in entries) for key in ("applied", "pending", "restored", "planned")}
    errors = sum("error" in entry for entry in entries)
    return (f"Changed: {counts['applied']}    Restored: {counts['restored']}    "
            f"Unconfirmed: {counts['pending']}    Remaining: {counts['planned']}    Errors: {errors}")


def recover_cli(args):
    """Works with the Windows executable even when the NetTools main window cannot start."""
    import threading
    from .windows import WindowsSystem
    output = []
    try:
        with WindowsSystem() as system:
            if len(args) != 1:
                raise ValueError(f"Pass one journal from {system.journal_dir}")
            data = undo(system, Path(args[0]), threading.Event(), output.append)
            output.append(summary(data))
            failed = any(e["state"] in ("pending", "applied") for e in data["changes"])
    except Exception as exc:
        output.append(str(exc))
        failed = True
    import sys
    if sys.stdout:
        print("\n".join(output))
    else:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "\n".join(output[-12:]), "NetTools Pro Recovery", 16 if failed else 64)
    return int(failed)
