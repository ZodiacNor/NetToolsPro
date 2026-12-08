"""Read Windows inventory and apply only the reviewed reversible operations."""
import contextlib
import ctypes
import hashlib
import os
from pathlib import Path
import re
import sys

from .catalog import (CRITICAL, DIAGNOSTICS, ESSENTIAL, KEEP, LENOVO_FEEDBACK, ONEDRIVE, SERVICES, TASKS,
                      UNKNOWN, UNREVIEWED, Inventory, Item, Rule, protect_dependents)

SERVICES_KEY = r"SYSTEM\CurrentControlSet\Services"
VERSION_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
POLICY = r"SOFTWARE\Policies\Microsoft\Windows\DataCollection"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
DISABLED_STARTUP = (bytes([3]) + bytes(11)).hex()
DIAGNOSTIC_NAME = "Windows diagnostic data"
START = {0: "Boot", 1: "System", 2: "Automatic", 3: "Manual / trigger", 4: "Disabled"}
SKU_OFF = {"enterprise", "enterprisen", "enterprises", "enterprisesn", "education",
           "educationn", "iotenterprise", "iotenterprises"}
SKU_BASIC = {"professional", "professionaln", "professionalworkstation",
             "professionalworkstationn", "professionaleducation", "professionaleducationn"}


def _registry(root, key, field, default=None):
    import winreg
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            return winreg.QueryValueEx(handle, field)[0]
    except FileNotFoundError:
        return default


def _keys(root, key):
    import winreg
    with winreg.OpenKey(root, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
        return [winreg.EnumKey(handle, i) for i in range(winreg.QueryInfoKey(handle)[0])]


def _mdm_registered():
    registered = ctypes.c_int()
    query = ctypes.WinDLL("MDMRegistration.dll").IsDeviceRegisteredWithManagement
    query.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_uint32, ctypes.c_wchar_p]
    query.restype = ctypes.c_long
    status = query(ctypes.byref(registered), 0, None)
    if status:
        raise OSError(f"Cannot verify Windows device management registration (0x{status & 0xffffffff:08x}).")
    return bool(registered.value)


def _managed(hklm, domain_member):
    if domain_member:
        return True
    if domain_member is None:
        raise OSError("Cannot verify Windows domain membership.")
    try:
        if _keys(hklm, r"SYSTEM\CurrentControlSet\Control\CloudDomainJoin\JoinInfo"):
            return True
    except FileNotFoundError:
        pass
    return _mdm_registered()


def _values(root, key, view):
    import winreg
    try:
        with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as handle:
            return [winreg.EnumValue(handle, i) for i in range(winreg.QueryInfoKey(handle)[1])]
    except FileNotFoundError:
        return []


def _exe(command):
    match = re.match(r'^\s*(?:"([^"]+)"|(.+?\.exe)(?:\s|$))', command or "", re.I)
    return Path(os.path.expandvars(match.group(1) or match.group(2))) if match else None


def _company(path):
    import win32api
    import pywintypes
    if not path or not path.is_absolute() or path.drive.startswith(chr(92)):
        return ""
    if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path.anchor)) != 3:
        return ""
    try:
        for lang, codepage in win32api.GetFileVersionInfo(str(path), r"\VarFileInfo\Translation"):
            company = win32api.GetFileVersionInfo(str(path), fr"\StringFileInfo\{lang:04x}{codepage:04x}\CompanyName")
            if company:
                return company.strip()
    except (pywintypes.error, OSError):
        pass
    return ""


def _text(value):
    if not value or not value.startswith("@"):
        return value or ""
    result = ctypes.create_unicode_buffer(2048)
    if ctypes.windll.shlwapi.SHLoadIndirectString(value, result, len(result), None) == 0:
        return result.value
    return ""


class WindowsSystem:
    def __enter__(self):
        if sys.platform != "win32":
            raise OSError("The debloater requires Windows.")
        import pythoncom
        pythoncom.CoInitialize()
        self.scheduler = None
        self.alternative_network = False
        self.notes = []
        return self

    def __exit__(self, *_):
        import pythoncom
        self.scheduler = None
        pythoncom.CoUninitialize()

    @property
    def identity(self):
        import winreg
        import win32api
        import win32security
        import win32con
        guid = _registry(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", "MachineGuid")
        if not guid:
            raise OSError("Cannot identify this Windows installation.")
        token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        return hashlib.sha256(guid.encode()).hexdigest(), win32security.ConvertSidToStringSid(sid)

    @property
    def journal_dir(self):
        from win32com.shell import shell, shellcon
        # Standard users cannot substitute journal files in Program Files.
        root = shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAM_FILES, 0, 0)
        return Path(root) / "NetTools Pro" / "Recovery"

    @contextlib.contextmanager
    def exclusive(self):
        import win32event
        import win32api
        mutex = win32event.CreateMutex(None, False, r"Global\NetToolsProDebloatOperation")
        try:
            result = win32event.WaitForSingleObject(mutex, 0)
            if result not in (0, 128):
                raise OSError("Another apply or undo operation is active.")
            try:
                yield
            finally:
                win32event.ReleaseMutex(mutex)
        finally:
            win32api.CloseHandle(mutex)

    def _services(self):
        import psutil
        import winreg
        import win32api
        hklm = winreg.HKEY_LOCAL_MACHINE
        system32 = Path(win32api.GetSystemDirectory()).resolve()
        runtime = {s.name().casefold(): s for s in psutil.win_service_iter()}
        items, groups, group_deps = [], {}, {}
        incomplete = False
        companies = {}
        for name in _keys(hklm, SERVICES_KEY):
            path = SERVICES_KEY + "\\" + name
            def value(field, default=None):
                return _registry(hklm, path, field, default)
            try:
                typ = value("Type", 0)
                if not typ & 0x3f:
                    continue
                kind = "Driver" if typ & 0x0f else "Service"
                group = value("Group", "")
                if group:
                    groups.setdefault(group.casefold(), []).append(name)
                group_deps[name] = value("DependOnGroup", [])
                deps = tuple(value("DependOnService", []))
                before = self.read("Service", name)
                number = before[0]
                raw = value("ImagePath", "")
                exe = _exe(raw)
                if exe not in companies:
                    companies[exe] = _company(exe)
                publisher = companies[exe]
                key = name.casefold()
                rule = SERVICES.get(key, UNREVIEWED)
                trusted = bool(publisher == "Microsoft Corporation" and exe and exe.parent.resolve() == system32)
                if trusted and exe.name.casefold() == "svchost.exe" and key in SERVICES:
                    dll = _registry(hklm, path + r"\Parameters", "ServiceDll", "")
                    dll = Path(os.path.expandvars(dll))
                    trusted = dll.parent.resolve() == system32 and _company(dll) == "Microsoft Corporation"
                if key == "wwansvc" and self.alternative_network:
                    from .catalog import feature
                    rule = feature("Provides mobile broadband alongside an active wired or Wi-Fi default route.",
                                   "Mobile data and cellular failover will stop working.")
                if key == "wslservice" and exe and publisher == "Microsoft Corporation":
                    from win32com.shell import shell, shellcon
                    folder = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAM_FILES, 0, 0))
                    trusted = exe.resolve() == (folder / "WSL" / "wslservice.exe").resolve()
                if not trusted:
                    rule = UNREVIEWED
                if kind == "Driver" or key in ESSENTIAL or number in (0, 1):
                    rule = KEEP
                if rule == UNREVIEWED:
                    purpose = _text(value("Description", ""))
                    rule = Rule(UNKNOWN, purpose or UNREVIEWED.purpose, UNREVIEWED.impact)
                status = "Not reported"
                if key in runtime:
                    try:
                        svc = runtime[key]
                        status = svc.status()
                        if status == "running" and svc.pid():
                            status += f" (PID {svc.pid()})"
                    except psutil.Error:
                        pass
                target = [4, False] if rule.level not in (UNKNOWN, CRITICAL) else None
                items.append(Item(kind, name, _text(value("DisplayName", "")) or name,
                                  publisher or "Unverified", status,
                                  "Automatic (delayed)" if before[1] else START.get(number, "Unknown"),
                                  rule, before, target, deps))
            except (OSError, ValueError):
                incomplete = True
        from dataclasses import replace
        for i, item in enumerate(items):
            extra = [dep for group in group_deps.get(item.name, []) for dep in groups.get(group.casefold(), [])]
            if extra:
                items[i] = replace(item, depends=item.depends + tuple(extra))
        if incomplete:
            self.notes.append("Service dependency inventory is incomplete. Service changes are locked.")
            items = [replace(i, reason="Incomplete dependency inventory.") for i in items]
        return items

    def _scheduled(self):
        from win32com.client import dynamic
        import pywintypes
        self.scheduler = dynamic.Dispatch("Schedule.Service")
        self.scheduler.Connect()
        result = []
        folders = [self.scheduler.GetFolder("\\")]
        while folders:
            folder = folders.pop()
            try:
                folders.extend(folder.GetFolders(0))
                for task in folder.GetTasks(1):
                    name = str(task.Path)
                    key = name.casefold()
                    rule = TASKS.get(key, UNREVIEWED)
                    author = ""
                    purpose = ""
                    try:
                        info = task.Definition.RegistrationInfo
                        author = _text(info.Author or "")
                        purpose = _text(info.Description or "")
                    except pywintypes.com_error:
                        rule = UNREVIEWED
                    # The reviewed paths are inside Windows' protected task namespace.
                    if key == LENOVO_FEEDBACK and not self._lenovo_feedback(task):
                        rule = UNREVIEWED
                    if rule == UNREVIEWED and purpose:
                        rule = Rule(UNKNOWN, purpose, UNREVIEWED.impact)
                    enabled = bool(task.Enabled)
                    state = {1: "Disabled", 2: "Queued", 3: "Ready", 4: "Running"}.get(task.State, "Unknown")
                    result.append(Item("Task", name, task.Name, author or "Unreported", state,
                                       "Enabled" if enabled else "Disabled", rule, enabled,
                                       False if key in TASKS else None))
            except pywintypes.com_error:
                self.notes.append(f"Some tasks in {folder.Path} could not be inspected.")
        return result

    @staticmethod
    def _lenovo_feedback(task):
        from win32com.shell import shell, shellcon
        import pywintypes
        try:
            actions = task.Definition.Actions
            if actions.Count != 1 or actions.Item(1).Type != 0:
                return False
            action = actions.Item(1)
            folder = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAM_FILESX86, 0, 0))
            exe = Path(os.path.expandvars(str(action.Path).strip('"'))).resolve()
            expected = folder / "Lenovo" / "Customer Feedback Program" / "Lenovo.TVT.CustomerFeedback.Agent.exe"
            return (exe == expected.resolve() and _company(exe).casefold() in {"lenovo", "lenovo group limited"}
                    and not str(action.Arguments or "").strip())
        except (OSError, pywintypes.com_error):
            return False

    def _onedrive_command(self, command):
        from win32com.shell import shell, shellcon
        exe = _exe(command)
        if not exe or exe.name.casefold() != "onedrive.exe" or _company(exe) != "Microsoft Corporation":
            return False
        roots = [shell.SHGetFolderPath(0, key, 0, 0) for key in
                 (shellcon.CSIDL_LOCAL_APPDATA, shellcon.CSIDL_PROGRAM_FILES, shellcon.CSIDL_PROGRAM_FILESX86)]
        paths = {Path(root, "Microsoft OneDrive", "OneDrive.exe").resolve() for root in roots}
        paths.add(Path(roots[0], "Microsoft", "OneDrive", "OneDrive.exe").resolve())
        return exe.resolve() in paths and bool(re.fullmatch(r'(?i)"?[^"]+?\.exe"?\s+/background\s*', command))

    @staticmethod
    def _startup_status(hive, label, name):
        section = "Run32" if label == "Machine32" else "Run"
        flag = _registry(hive, STARTUP_APPROVED + chr(92) + section, name)
        if flag is None:
            return "At sign-in", ""
        # Unknown Explorer formats are display-only.
        if isinstance(flag, bytes) and len(flag) == 12:
            state = int.from_bytes(flag[:4], "little")
            if state == 2:
                return "Enabled at sign-in", ""
            if state == 3:
                return "Disabled at sign-in", "Windows already suppresses this startup entry."
        return "Startup state unverified", "Windows has a separate startup approval for this entry."

    def _startup(self):
        import winreg
        from win32com.shell import shell, shellcon
        result = []
        for label, hive, view in (("User", winreg.HKEY_CURRENT_USER, winreg.KEY_WOW64_64KEY),
                                  ("Machine", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                                  ("Machine32", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)):
            for name, value, typ in _values(hive, RUN, view):
                command = value if isinstance(value, str) else ""
                reviewed = (label == "User" and name == "OneDrive" and typ == winreg.REG_SZ
                            and self._onedrive_command(command))
                status, reason = self._startup_status(hive, label, name)
                if reviewed:
                    before = self.read("Startup preference", "User/OneDrive")
                    if _registry(hive, r"Software\Policies\Microsoft\OneDrive", "EnableAutoStart") == 1:
                        reason = "OneDrive startup is required by policy."
                    result.append(Item("Startup preference", "User/OneDrive", name, "Microsoft Corporation",
                                       status, "Current user at sign-in", ONEDRIVE, before, DISABLED_STARTUP,
                                       reason=reason))
                else:
                    result.append(Item("Startup", label + "/" + name, name, _company(_exe(command)) or "Unverified",
                                       status, "Run entry", UNREVIEWED, command, None, reason=reason))
            for name, _, _ in _values(hive, RUN + "Once", view):
                result.append(Item("Startup once", label + "/" + name, name, "Unverified", "Next sign-in",
                                   "One-time startup", UNREVIEWED))
        for key in (shellcon.CSIDL_STARTUP, shellcon.CSIDL_COMMON_STARTUP):
            folder = Path(shell.SHGetFolderPath(0, key, 0, 0))
            if folder.is_dir():
                for path in folder.iterdir():
                    if path.name.casefold() != "desktop.ini":
                        result.append(Item("Startup folder", str(path), path.name, "Unverified", "At sign-in",
                                           "Startup folder", UNREVIEWED))
        return result

    def inventory(self):
        import winreg
        import pywintypes
        from dataclasses import replace
        from win32com.client import GetObject
        self.notes = []
        hklm = winreg.HKEY_LOCAL_MACHINE
        sku = _registry(hklm, VERSION_KEY, "EditionID", "Unknown")
        build = _registry(hklm, VERSION_KEY, "CurrentBuildNumber", "?")
        org = None
        model = "Unknown hardware"
        try:
            wmi = GetObject(r"winmgmts:\\.\root\cimv2")
            host = next(iter(wmi.ExecQuery("SELECT Manufacturer, Model, PartOfDomain FROM Win32_ComputerSystem")))
            model = f"{host.Manufacturer} {host.Model}"
            org = _managed(hklm, host.PartOfDomain)
            devices = wmi.ExecQuery("SELECT PNPClass FROM Win32_PnPEntity WHERE PNPClass='Biometric' OR PNPClass='Modem'")
            classes = {str(d.PNPClass) for d in devices}
            self.notes.append("Detected biometric/modem device classes: " + (", ".join(sorted(classes)) or "none reported") +
                              ". Sign-in and cellular access remain protected.")
        except (pywintypes.com_error, OSError, StopIteration):
            org = None
            self.notes.append("Hardware or management inventory incomplete.")
        try:
            enabled = [str(obj.Name) for obj in wmi.ExecQuery("SELECT Name FROM Win32_OptionalFeature WHERE InstallState=1")
                       if any(s in str(obj.Name).lower() for s in ("linux", "hyper-v", "container", "virtualmachine"))]
            self.notes.append("Enabled virtualization features: " + (", ".join(enabled) or "none reported"))
        except (NameError, pywintypes.com_error):
            self.notes.append("Optional feature inventory unavailable.")
        try:
            net = GetObject(r"winmgmts:\\.\root\StandardCimv2")
            adapters = {int(n.InterfaceIndex) for n in net.ExecQuery(
                "SELECT InterfaceIndex, NdisPhysicalMedium, HardwareInterface FROM MSFT_NetAdapter")
                if n.HardwareInterface and n.NdisPhysicalMedium in (9, 14)}
            self.alternative_network = any(int(r.InterfaceIndex) in adapters for r in net.ExecQuery(
                "SELECT InterfaceIndex FROM MSFT_NetRoute WHERE DestinationPrefix='0.0.0.0/0' OR DestinationPrefix='::/0'"))
        except (pywintypes.com_error, TypeError, ValueError):
            self.alternative_network = False
        items = self._services()
        for collect, label in ((self._scheduled, "Scheduled tasks"), (self._startup, "Startup entries")):
            try:
                items.extend(collect())
            except (pywintypes.com_error, OSError):
                self.notes.append(f"{label} could not be completely inspected.")
        before = self.read("Privacy", DIAGNOSTIC_NAME)
        target = 0 if sku.casefold() in SKU_OFF else 1
        reason = ""
        if sku.casefold() not in SKU_OFF | SKU_BASIC:
            reason = "No verified writable policy for this edition. Review Diagnostics & feedback in Windows Settings."
        if before is not None and before != target:
            reason = "An existing administrative policy controls this setting."
        items.append(Item("Privacy", DIAGNOSTIC_NAME, DIAGNOSTIC_NAME, "Microsoft", self.diagnostic_status(),
                          f"Supported minimum: {target}" if not reason else "Review Windows Settings",
                          DIAGNOSTICS, before, target, reason=reason))
        if org is not False:
            reason = "Organization-managed device." if org else "Device management state could not be verified."
            self.notes.append(reason + " Changes are locked.")
            items = [replace(i, reason=reason) for i in items]
        machine, account = self.identity
        return Inventory(machine, account, model, f"{sku} (build {build})", protect_dependents(items), self.notes[:])

    def diagnostic_status(self):
        import winreg
        hklm = winreg.HKEY_LOCAL_MACHINE
        from .diagnostics import collection_level
        level = collection_level()
        label = {0: "off", 1: "required", 2: "enhanced", 3: "optional"}.get(level, "unavailable")
        configured = _registry(hklm, POLICY, "AllowTelemetry")
        return f"Policy: {configured if configured is not None else 'unset'}; Windows effective level: {label}"

    def read(self, kind, name):
        import winreg
        hklm = winreg.HKEY_LOCAL_MACHINE
        if kind == "Service":
            path = SERVICES_KEY + "\\" + name
            number = _registry(hklm, path, "Start")
            if number is None:
                raise OSError(f"Service no longer exists: {name}")
            return [number, number == 2 and bool(_registry(hklm, path, "DelayedAutoStart", 0))]
        if kind == "Task" and name.casefold() in TASKS:
            if not self.scheduler:
                from win32com.client import dynamic
                self.scheduler = dynamic.Dispatch("Schedule.Service")
                self.scheduler.Connect()
            folder, _, leaf = name.rpartition("\\")
            return bool(self.scheduler.GetFolder(folder).GetTask(leaf).Enabled)
        if kind == "Privacy" and name == DIAGNOSTIC_NAME:
            return _registry(hklm, POLICY, "AllowTelemetry")
        if kind == "Startup preference" and name == "User/OneDrive":
            flag = _registry(winreg.HKEY_CURRENT_USER, STARTUP_APPROVED + r"\Run", "OneDrive")
            return flag.hex() if isinstance(flag, bytes) else flag
        if kind == "Startup" and name == "User/OneDrive":
            return _registry(winreg.HKEY_CURRENT_USER, RUN, "OneDrive")
        raise ValueError("Unsupported component.")

    def write(self, kind, name, value):
        import winreg
        if kind == "Service" and name.casefold() in SERVICES and name.casefold() != "wbiosrvc":
            if not isinstance(value, list) or len(value) != 2 or value[0] not in (2, 3, 4) or type(value[1]) is not bool:
                raise ValueError("Invalid service state.")
            set_startup_mode(name, value)
        elif kind == "Task" and name.casefold() in TASKS and type(value) is bool:
            self.read(kind, name)
            folder, _, leaf = name.rpartition("\\")
            task = self.scheduler.GetFolder(folder).GetTask(leaf)
            if name.casefold() == LENOVO_FEEDBACK and not self._lenovo_feedback(task):
                raise ValueError("The vendor task identity has changed.")
            task.Enabled = value
        elif kind == "Privacy" and name == DIAGNOSTIC_NAME and (value is None or type(value) is int and value in range(4)):
            self._set_value(winreg.HKEY_LOCAL_MACHINE, POLICY, "AllowTelemetry", value, winreg.REG_DWORD)
        elif kind == "Startup preference" and name == "User/OneDrive":
            hive = winreg.HKEY_CURRENT_USER
            if not self._onedrive_command(_registry(hive, RUN, "OneDrive", "")):
                raise ValueError("OneDrive startup registration has changed.")
            if _registry(hive, r"Software\Policies\Microsoft\OneDrive", "EnableAutoStart") == 1:
                raise ValueError("OneDrive startup is required by policy.")
            flag = bytes.fromhex(value) if isinstance(value, str) else None
            if value is not None and (flag is None or len(flag) != 12 or
                                      int.from_bytes(flag[:4], "little") not in (2, 3)):
                raise ValueError("Unrecognized Windows startup preference.")
            self._set_value(hive, STARTUP_APPROVED + r"\Run", "OneDrive", flag, winreg.REG_BINARY)
        elif kind == "Startup" and name == "User/OneDrive" and (value is None or self._onedrive_command(value)):
            self._set_value(winreg.HKEY_CURRENT_USER, RUN, "OneDrive", value, winreg.REG_SZ)
        else:
            raise ValueError("Unsupported change.")

    @staticmethod
    def _set_value(hive, path, field, value, typ):
        import winreg
        with winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as key:
            if value is None:
                winreg.DeleteValue(key, field)
            else:
                winreg.SetValueEx(key, field, 0, typ, value)


def set_startup_mode(name, value):
    import win32service as scm
    manager = scm.OpenSCManager(None, None, scm.SC_MANAGER_CONNECT)
    try:
        svc = scm.OpenService(manager, name, scm.SERVICE_CHANGE_CONFIG | scm.SERVICE_QUERY_CONFIG)
        try:
            scm.ChangeServiceConfig(svc, scm.SERVICE_NO_CHANGE, value[0], scm.SERVICE_NO_CHANGE,
                                    None, None, 0, None, None, None, None)
            if value[0] == 2:
                scm.ChangeServiceConfig2(svc, scm.SERVICE_CONFIG_DELAYED_AUTO_START_INFO, value[1])
        finally:
            scm.CloseServiceHandle(svc)
    finally:
        scm.CloseServiceHandle(manager)
