"""Rules keyed by stable Windows identifiers. Unreviewed components stay locked."""
from dataclasses import dataclass, replace

CRITICAL = "System critical"
FEATURE = "Feature dependent"
OPTIONAL = "Nonessential"
UNKNOWN = "Unassessed"
MODES = ("Choose Your Own", "Safe Automatic", "Bare Bones")


@dataclass(frozen=True)
class Rule:
    level: str
    purpose: str
    impact: str


@dataclass(frozen=True)
class Item:
    kind: str
    name: str
    title: str
    publisher: str
    status: str
    start: str
    rule: Rule
    before: object = None
    target: object = None
    depends: tuple = ()
    reason: str = ""

    @property
    def key(self):
        return self.kind, self.name.casefold()

    @property
    def selectable(self):
        return self.rule.level in (OPTIONAL, FEATURE) and self.target != self.before and not self.reason


@dataclass
class Inventory:
    machine: str
    account: str
    model: str
    edition: str
    items: list
    notes: list


def feature(purpose, impact):
    return Rule(FEATURE, purpose, impact)


def optional(purpose, impact):
    return Rule(OPTIONAL, purpose, impact)


KEEP = Rule(CRITICAL, "Supports a protected system function.", "Retained for boot, access, protection or recovery.")
UNREVIEWED = Rule(UNKNOWN, "No verified rule for this component.", "Its dependencies or feature impact are unknown.")
SERVICES = {
    "fax": feature("Sends and receives faxes.", "Windows Fax and Scan loses fax support."),
    "spooler": feature("Queues local and network print jobs.", "Printing, including Print to PDF, becomes unavailable."),
    "wsearch": feature("Indexes files and mail for search.", "Search and Outlook indexing may become slower or incomplete."),
    "xboxgipsvc": feature("Manages Xbox accessories.", "Xbox accessory management may stop working."),
    "xblauthmanager": feature("Authenticates games with Xbox Live.", "Xbox sign-in in games may fail."),
    "xblgamesave": feature("Synchronizes Xbox game saves.", "Cloud saves may stop synchronizing."),
    "xboxnetapisvc": feature("Provides Xbox Live networking.", "Xbox multiplayer features may stop working."),
    "mapsbroker": feature("Manages downloaded maps.", "Offline maps may stop updating."),
    "ssdpsrv": feature("Discovers local UPnP devices.", "Network device discovery may stop working."),
    "upnphost": feature("Hosts UPnP devices.", "Hosted UPnP devices may become unavailable."),
    "stisvc": feature("Provides image acquisition for scanners.", "Scanner and camera import workflows may fail."),
    "wslservice": feature("Runs Windows Subsystem for Linux.", "WSL distributions and dependent containers may stop working."),
    "lxssmanager": feature("Manages Windows Subsystem for Linux.", "WSL sessions may fail to start."),
    "retaildemo": feature("Supports the retail demonstration experience.", "Retail demonstration content may stop working."),
    "wbiosrvc": Rule(CRITICAL, "Enables biometric authentication.", "The available fallback sign-in method cannot be established safely."),
    "wwansvc": Rule(CRITICAL, "Manages cellular network access.", "The modem can be the only network path, including when disconnected."),
}
ESSENTIAL = frozenset("""
rpcss dcomlaunch rpceptmapper eventlog schedule plugplay power profsvc usermanager
samss keyiso cryptsvc bfe mpssvc windefend sense securityhealthservice wscsvc
wuauserv usosvc waasmedicsvc trustedinstaller bits dhcp dnscache nlasvc wlansvc
dot3svc netman nsi winmgmt workstation lanmanworkstation audiosrv audioendpointbuilder
winrm termservice hns vmcompute bdesvc vaultsvc appinfo gpsvc netlogon
""".split())
TASKS = {
    r"\microsoft\windows\customer experience improvement program\consolidator":
        optional("Aggregates Windows Customer Experience Improvement Program data.", "Participation data will no longer be consolidated by this task."),
    r"\microsoft\windows\customer experience improvement program\usbceip":
        optional("Collects USB reliability statistics for the improvement program.", "Optional USB participation reports will stop."),
    r"\microsoft\windows\customer experience improvement program\kernelceiptask":
        optional("Collects kernel usage statistics for the improvement program.", "Optional kernel participation reports will stop."),
    r"\microsoft\windows\feedback\siuf\dmclient":
        optional("Schedules Windows feedback prompts.", "Automatic feedback prompts may stop."),
    r"\microsoft\windows\feedback\siuf\dmclientonscenariodownload":
        optional("Schedules feedback prompts after scenario downloads.", "Scenario feedback prompts may stop."),
}
LENOVO_FEEDBACK = r"\lenovo\lenovo customer feedback program 64"
TASKS[LENOVO_FEEDBACK] = optional("Uploads participation data for the Lenovo Customer Feedback Program.",
                                 "This Lenovo feedback task will stop uploading participation data.")
DIAGNOSTICS = optional("Controls Windows diagnostic data collection.", "Uses the lowest diagnostic level supported by this Windows edition.")
ONEDRIVE = feature("Starts OneDrive when you sign in.", "Sync will wait until you start OneDrive. Files already on disk are retained.")


def protect_dependents(items):
    """A retained service or driver must keep every prerequisite it can start."""
    services = {item.name.casefold(): item for item in items if item.kind == "Service"}
    pending = list(item for item in items if item.kind in ("Service", "Driver") and
                   (item.rule.level in (UNKNOWN, CRITICAL) or item.reason))
    locked = {}
    while pending:
        item = pending.pop()
        for dependency in item.depends:
            name = dependency.casefold()
            if name in services and name not in locked:
                locked[name] = f"Required by {item.name}."
                pending.append(services[name])
    return [replace(item, rule=Rule(CRITICAL, item.rule.purpose, locked[item.name.casefold()]),
                    reason=locked[item.name.casefold()])
            if item.kind == "Service" and item.name.casefold() in locked else item for item in items]


def selection(items, mode, manual=()):
    """Return the exact plan, stopping dependents before their prerequisites."""
    if mode not in MODES:
        raise ValueError("Unknown profile.")
    selections = set(manual)
    selected = {item.key: item for item in items if item.selectable and (
        (mode == MODES[0] and item.key in selections) or
        (mode == MODES[1] and item.rule.level == OPTIONAL) or mode == MODES[2])}
    # An enabled component left outside the selection keeps its dependencies.
    # Iterate to a fixed point for transitive and manually excluded dependents.
    while True:
        required = {("Service", dep.casefold()) for item in items if item.key not in selected
                    and item.kind in ("Service", "Driver") for dep in item.depends}
        remove = selected.keys() & required
        if not remove:
            break
        for key in remove:
            selected.pop(key)
    ordered = []
    while selected:
        required = {("Service", dep.casefold()) for item in selected.values() for dep in item.depends}
        ready = [item for key, item in selected.items() if key not in required]
        if not ready:
            break  # An unresolved dependency cycle remains protected.
        ordered.extend(ready)
        for item in ready:
            selected.pop(item.key)
    return ordered
