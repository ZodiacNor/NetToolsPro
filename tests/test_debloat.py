"""Machine-aware profile selection and Windows change journal regressions."""
import contextlib
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

from modules.debloat.catalog import (CRITICAL, DIAGNOSTICS, KEEP, MODES, SERVICES, UNREVIEWED,
                                    Inventory, Item, protect_dependents, selection)
from modules.debloat.operations import apply, load_journal, undo


def service(name, rule, deps=()):
    return Item("Service", name, name, "Microsoft", "Stopped", "Manual", rule, [3, False], [4, False], deps)


class TestSystem:
    identity = ("machine-a", "user-a")

    def __init__(self, directory, rows):
        self.journal_dir = Path(directory)
        self.rows = rows
        self.values = {row.key: row.before for row in rows}
        self.writes = []
        self.fail = False

    def inventory(self):
        return Inventory(*self.identity, "Test PC", "Test edition",
                         [replace(row, before=self.values[row.key]) for row in self.rows], [])

    def exclusive(self):
        return contextlib.nullcontext()

    def diagnostic_status(self):
        return "Policy verified"

    def read(self, kind, name):
        return self.values[kind, name.casefold()]

    def write(self, kind, name, value):
        self.writes.append(name)
        self.values[kind, name.casefold()] = value
        if self.fail:
            self.fail = False
            raise OSError("Interrupted after write")


class ProfileTests(unittest.TestCase):
    def test_machine_examples(self):
        for model, extra in (("Dell", "DellThermal"), ("ASUS", "AsusPTPService"),
                             ("HP", "HPHotkey"), ("Lenovo", "LenovoPower"), ("Custom", "FanController")):
            with self.subTest(model=model):
                rows = [service(extra, UNREVIEWED), service("WwanSvc", SERVICES["wwansvc"]),
                        service("WbioSrvc", SERVICES["wbiosrvc"]), service("Security", KEEP),
                        service("XblGameSave", SERVICES["xblgamesave"]),
                        Item("Task", "CEIP", "Feedback", "Microsoft", "Ready", "Enabled", DIAGNOSTICS, True, False)]
                self.assertEqual(selection(rows, MODES[0]), [])
                self.assertEqual([i.name for i in selection(rows, MODES[1])], ["CEIP"])
                self.assertEqual({i.name for i in selection(rows, MODES[2])}, {"CEIP", "XblGameSave"})

    def test_dependencies_and_order(self):
        base = service("base", SERVICES["fax"])
        child = service("child", SERVICES["spooler"], ("base",))
        rows = [base, child]
        self.assertFalse(selection(rows, MODES[0], [base.key]))
        self.assertEqual(selection(rows, MODES[2]), [child, base])
        protected = protect_dependents([*rows, service("driver", UNREVIEWED, ("child",))])
        self.assertTrue(all(i.rule.level == CRITICAL for i in protected[:2]))
        self.assertFalse(selection(protected, MODES[2]))

    def test_changed_inventory_never_applies_unreviewed_targets(self):
        with tempfile.TemporaryDirectory() as folder:
            base = service("Fax", SERVICES["fax"])
            sys = TestSystem(folder, [base, service("new dependent", SERVICES["spooler"], ("Fax",))])
            with self.assertRaises(ValueError):
                apply(sys, MODES[2], [base], threading.Event(), lambda _: None)
            self.assertFalse(sys.writes)

    def test_crash_window_conflicts_and_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            row = service("Fax", SERVICES["fax"])
            sys = TestSystem(folder, [row])
            sys.fail = True
            stop = threading.Event()
            path, data = apply(sys, MODES[2], [row], stop, lambda _: None)
            self.assertEqual(data["changes"][0]["state"], "pending")
            sys.values[row.key] = [2, True]
            result = undo(sys, path, stop, lambda _: None)
            self.assertIn("conflicts", result["changes"][0]["error"])
            self.assertEqual(sys.values[row.key], [2, True])
            sys.values[row.key] = row.target
            self.assertEqual(undo(sys, path, stop, lambda _: None)["changes"][0]["state"], "restored")
            undo(sys, path, stop, lambda _: None)
            self.assertEqual(len(sys.writes), 2)
            sys.identity = ("other", "user-a")
            with self.assertRaises(ValueError):
                load_journal(sys, path)

    def test_absent_value_delayed_start_and_foreign_path(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = [replace(service("Spooler", SERVICES["spooler"]), before=[2, True]),
                    Item("Privacy", "Windows diagnostic data", "Diagnostic data", "Microsoft",
                         "Ready", "Unset", DIAGNOSTICS, None, 0)]
            sys = TestSystem(folder, rows)
            stop = threading.Event()
            path, data = apply(sys, MODES[2], rows, stop, lambda _: None)
            self.assertTrue(all(e["state"] == "applied" for e in data["changes"]))
            self.assertFalse(selection(sys.inventory().items, MODES[2]))
            undo(sys, path, stop, lambda _: None, dry=True)
            self.assertEqual(sys.values[rows[0].key], [4, False])
            undo(sys, path, stop, lambda _: None)
            self.assertEqual(sys.values, {r.key: r.before for r in rows})
            with self.assertRaises(ValueError):
                load_journal(sys, path.parent.parent / path.name)

class RecoveryControlTests(unittest.TestCase):
    def test_transient_windows_retry_preserves_atomic_journal(self):
        import os
        from unittest.mock import patch
        from modules.debloat.operations import _save
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory, "recovery.json")
            journal.write_text("{}", encoding="utf-8")
            locked = PermissionError("Destination is temporarily in use")
            locked.winerror = 5
            replace_file = os.replace
            attempts = []
            def briefly_locked(source, destination):
                attempts.append(destination)
                if len(attempts) == 1:
                    raise locked
                replace_file(source, destination)
            with patch("modules.debloat.operations.os.replace", side_effect=briefly_locked):
                _save(journal, {"state": "verified"})
            self.assertEqual(attempts, [journal, journal])
            self.assertEqual(json.loads(journal.read_text()), {"state": "verified"})

    def test_journal_failure_before_change_and_cancellation(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as folder:
            item = service("Fax", SERVICES["fax"])
            sys = TestSystem(folder, [item])
            stop = threading.Event()
            with patch("modules.debloat.operations.load_journal", return_value={}):
                with self.assertRaises(OSError):
                    apply(sys, MODES[2], [item], stop, lambda _: None)
            self.assertFalse(sys.writes)
            stop.set()
            _, data = apply(sys, MODES[2], [item], stop, lambda _: None)
            self.assertEqual(data["changes"][0]["state"], "planned")
            self.assertFalse(sys.writes)

    def test_managed_or_already_disabled_is_never_scheduled(self):
        optional = Item("Task", "feedback", "Feedback", "Microsoft", "Disabled", "Disabled",
                        DIAGNOSTICS, False, False)
        managed = replace(optional, name="managed", before=True, reason="Managed by your organization.")
        for mode in MODES:
            self.assertFalse(selection([optional, managed], mode, [optional.key, managed.key]))

class LegacyBackupTests(unittest.TestCase):
    def test_restore_dialog_accepts_both_encodings_and_rejects_a_bad_later_row(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import nettools
        from nettools import SystemToolsFrame
        frame = SimpleNamespace(_abort_if_running=lambda: False)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "backup.json")
            valid = [{"Name": "Spooler", "StartType": "Automatic", "Status": "Running"}]
            for encoding, contents, valid_file in (("utf-8-sig", valid, True), ("utf-8", valid, True),
                                                  ("utf-8", valid + [{"Name": "Fax"}], False)):
                path.write_text(json.dumps(contents), encoding=encoding)
                with (
                    self.subTest(encoding=encoding, valid=valid_file),
                    patch.object(nettools.filedialog, "askopenfilename", return_value=str(path)),
                    patch.object(nettools.messagebox, "askyesno", return_value=False) as confirm,
                    patch.object(nettools.messagebox, "showerror") as error
                ):
                    SystemToolsFrame._run_restore(frame)
                    self.assertEqual(confirm.called, valid_file)
                    self.assertEqual(error.called, not valid_file)

@unittest.skipUnless(sys.platform == "win32", "Windows task metadata")
class VendorIdentityTests(unittest.TestCase):
    def test_lenovo_feedback_requires_one_expected_action_and_publisher(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from win32com.shell import shell, shellcon
        from modules.debloat.windows import WindowsSystem
        root = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAM_FILESX86, 0, 0))
        exe = root / "Lenovo" / "Customer Feedback Program" / "Lenovo.TVT.CustomerFeedback.Agent.exe"
        action = SimpleNamespace(Type=0, Path=str(exe), Arguments="")
        actions = SimpleNamespace(Count=1, Item=Mock(return_value=action))
        task = SimpleNamespace(Definition=SimpleNamespace(Actions=actions))
        with patch("modules.debloat.windows._company", return_value="Lenovo") as company:
            self.assertTrue(WindowsSystem._lenovo_feedback(task))
            company.return_value = "Different publisher"
            self.assertFalse(WindowsSystem._lenovo_feedback(task))
            company.return_value = "Lenovo"
            action.Path = str(root / "Another app" / exe.name)
            self.assertFalse(WindowsSystem._lenovo_feedback(task))
            action.Path = str(exe)
            actions.Count = 2
            self.assertFalse(WindowsSystem._lenovo_feedback(task))

class StartupApprovalTests(unittest.TestCase):
    def test_disabled_or_ambiguous_explorer_startup_entries_are_held(self):
        from modules.debloat.windows import WindowsSystem
        from unittest.mock import patch
        for flag, locked in [(None, False), (bytes([2])+bytes(11), False),
                             (bytes([3])+bytes(11), True), (b"unexpected", True)]:
            with self.subTest(flag=flag), patch("modules.debloat.windows._registry", return_value=flag):
                _, reason = WindowsSystem._startup_status(None, "User", "OneDrive")
                self.assertEqual(bool(reason), locked)

class ManagementTests(unittest.TestCase):
    def test_domain_cloud_and_mdm_are_checked_independently(self):
        from modules.debloat.windows import _managed
        from unittest.mock import patch
        for domain, cloud, mdm, expected in [
            (True, [], False, True), (False, ["joined"], False, True),
            (False, [], True, True), (False, [], False, False)
        ]:
            with self.subTest(domain=domain, cloud=cloud, mdm=mdm), (
                patch("modules.debloat.windows._keys", return_value=cloud)
            ), patch("modules.debloat.windows._mdm_registered", return_value=mdm):
                self.assertEqual(_managed(None, domain), expected)

    def test_unknown_management_propagates_to_read_only_inventory(self):
        from modules.debloat.windows import _managed
        from unittest.mock import patch
        with patch("modules.debloat.windows._keys", side_effect=FileNotFoundError), (
            patch("modules.debloat.windows._mdm_registered", side_effect=OSError)
        ):
            with self.assertRaises(OSError):
                _managed(None, False)
            with self.assertRaises(OSError):
                _managed(None, None)

@unittest.skipUnless(sys.platform == "win32", "Windows startup preferences")
class OneDriveStartupTests(unittest.TestCase):
    def test_user_preference_leaves_the_run_command_in_place(self):
        import winreg
        from unittest.mock import patch
        from modules.debloat.windows import DISABLED_STARTUP, STARTUP_APPROVED, WindowsSystem
        system = WindowsSystem()
        with (patch("modules.debloat.windows._registry", side_effect=["OneDrive.exe", None]),
              patch.object(system, "_onedrive_command", return_value=True),
              patch.object(system, "_set_value") as write):
            system.write("Startup preference", "User/OneDrive", DISABLED_STARTUP)
            write.assert_called_once_with(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED + r"\Run",
                                          "OneDrive", bytes.fromhex(DISABLED_STARTUP), winreg.REG_BINARY)
