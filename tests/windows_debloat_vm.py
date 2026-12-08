"""Opt-in apply/reboot/undo acceptance inside a disposable NetTools Windows VM."""
import argparse
import ctypes
from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import threading
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules.debloat.catalog import MODES, selection
from modules.debloat.operations import apply, undo
from modules.debloat.windows import WindowsSystem


def acceptance(work, log):
    def store(value):
        state.write_text(json.dumps(value), encoding="utf-8")
    with WindowsSystem() as system:
        inv = system.inventory()
        if "QEMU" not in inv.model or socket.gethostname().upper() not in ("NETTOOLS-PRO", "NETTOOLS-EDU"):
            raise RuntimeError("This test is restricted to the dedicated offline acceptance guests.")
        if not ctypes.windll.shell32.IsUserAnAdmin():
            raise PermissionError("The apply/reboot acceptance worker needs an elevated token.")
        work.mkdir(exist_ok=True)
        state = work / "progress.json"
        progress = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {"phase": 0}
        phase = progress["phase"]
        stop = threading.Event()
        if phase == 6:
            log("NATIVE ACCEPTANCE ALREADY COMPLETE")
            return
        mode = MODES[phase // 2]
        log(f"PHASE {phase} {mode} {inv.edition} {len(inv.items)} objects")
        if phase % 2 == 0:
            manual = next(([row.key] for name in ("Fax", "RetailDemo", "MapsBroker", "XblGameSave")
                           for row in inv.items if row.kind == "Service" and row.name == name
                           and selection(inv.items, MODES[0], [row.key])), [])
            plan = selection(inv.items, mode, manual)
            assert plan, "The reviewed profile unexpectedly selected nothing"
            progress["critical"] = {n: system.read("Service", n) for n in
                                    ("RpcSs", "Dhcp", "EventLog", "WinDefend", "wuauserv", "MpsSvc")}
            path, result = apply(system, mode, plan, stop, log)
            for entry in result["changes"]:
                assert entry["state"] == "applied", f"{entry['name']}: {entry.get('error',entry['state'])}"
            log(f"APPLIED {len(plan)} items")
            progress["journal"] = str(path)
            store(dict(progress, phase=phase+1))
        else:
            for n, value in progress["critical"].items():
                assert system.read("Service", n) == value, n
            path = Path(progress["journal"])
            expected = json.loads(path.read_text(encoding="utf-8"))["changes"]
            for e in expected:
                assert system.read(e["kind"], e["name"]) == e["after"], e["name"]
            log("AFTER BOOT " + system.diagnostic_status())
            restored = undo(system, path, stop, log)
            assert all(e["state"] == "restored" for e in restored["changes"]), str(restored)
            for e in expected:
                assert system.read(e["kind"], e["name"]) == e["before"], e["name"]
            log("RESTORED " + str(len(expected)))
            store({"phase": phase+1})
            if phase == 5:
                log("NATIVE ACCEPTANCE COMPLETE")
                return
        log("REBOOT")
        subprocess.run(["shutdown.exe", "/r", "/t", "0"], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exercise-isolated-vm", action="store_true", required=True)
    parser.parse_args()
    acceptance(Path(os.environ["ProgramData"]) / "NetToolsAcceptance", print)
