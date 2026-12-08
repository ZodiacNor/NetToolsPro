![NetTools Pro](docs/media/banner.webp)

# NetTools Pro

NetTools Pro brings network diagnostics and IP camera tools into one desktop app for Windows and Linux. A field technician can trace a connection, find a camera on the local network and open its feed alongside three others. A network administrator can use the same workspace to watch interface traffic or look up a subnet offline.

[Latest stable release · v1.10.0](https://github.com/ZodiacNor/NetToolsPro/releases/tag/v1.10.0) · [Try the 1.11.0 Windows debloater](https://github.com/ZodiacNor/NetToolsPro/releases/tag/v1.11.0-rc.1) · [Screenshots](#screenshots) · [Run from source](#run-from-source)

## Download and run

| Platform | Stable 1.10.0 | Release candidate 1.11.0 RC 1 |
| --- | --- | --- |
| Windows x64 | [Download EXE](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/NetToolsPro-windows-x64.exe) | [Download EXE with Windows debloater](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.11.0-rc.1/NetToolsPro-windows-x64.exe) |
| Linux x86_64 | [Download Linux binary](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/NetToolsPro-linux-x86_64.bin) | [Download Linux candidate](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.11.0-rc.1/NetToolsPro-linux-x86_64.bin) |
| SHA-256 checksums | [Stable checksums](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/SHA256SUMS.txt) | [Candidate checksums](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.11.0-rc.1/SHA256SUMS.txt) |

Both portable builds include Python. On Windows, double-click the executable. On Linux, run these commands in the download directory.

```sh
chmod +x NetToolsPro-linux-x86_64.bin
./NetToolsPro-linux-x86_64.bin
```

## Windows debloater in 1.11.0 RC 1

Open **System Tools → Analyze background components** to inspect services, startup entries, scheduled tasks and diagnostic settings on this PC. Select a row to see its function, criticality and the effect of disabling it.

| Profile | What it selects |
| --- | --- |
| **Choose Your Own** | Starts with an empty selection. Pick individual eligible components and review their dependencies. |
| **Safe Automatic** | Selects verified nonessential components and the lowest diagnostic setting supported by the Windows edition. |
| **Bare Bones** | Also selects eligible features such as printing or OneDrive startup. Review each consequence before applying. System stability cannot be guaranteed. |

![Choose Your Own on Windows 10 Education, with the Fax service selected and its purpose and impact displayed](docs/screenshots/windows-background-components.png)

You can review the list as a standard user. Applying or undoing changes requires administrator rights. Unknown components stay protected. Device management and service dependencies can also lock individual settings or the entire inventory.

Choose **Undo a run** to restore the values recorded for the same PC and account. If the main window cannot open, use the journal path shown when the changes were applied and run the following from an elevated terminal.

```text
NetToolsPro.exe --debloat-undo "C:\Program Files\NetTools Pro\Recovery\your-journal.json"
```

All three profiles were tested through reboot and recovery on Windows 10 Pro, Windows 10 Education and Windows 11 Pro. [Release notes and test results](docs/releases/v1.11.0-rc.1.md)

## Screenshots

The following images show the 1.10.2 Linux workspace on an isolated demonstration network. The Windows screenshot above comes from the 1.11.0 candidate.

### Network overview

The dashboard puts the machine’s local address and gateway next to live transfer rates and resource usage. Use the quick-launch buttons to start a check, or press **Ctrl+K**, type a tool name and press **Enter**.

![Dashboard showing live network traffic, the local address and gateway, quick-launch tools and a completed traceroute](docs/screenshots/workspace-dashboard.png)

### Camera stream wall

Select a slot and paste a stream URL, or open a camera from Camera Finder. Each of the four slots can display a separate feed. Here the viewer is playing four local MJPEG test patterns. It also supports RTSP and HTTP JPEG snapshots.

![Four distinct MJPEG test patterns playing simultaneously in the NetTools Pro stream wall](docs/screenshots/stream-viewer.png)

| Camera Finder | Bandwidth Monitor |
| --- | --- |
| [![Camera Finder with a demonstration subnet and discovery methods selected](docs/screenshots/camera-finder.png)](docs/screenshots/camera-finder.png) | [![Bandwidth Monitor graph showing traffic from the local video feeds](docs/screenshots/bandwidth-monitor.png)](docs/screenshots/bandwidth-monitor.png) |
| Choose which discovery methods to use, including ONVIF and SSDP. | Follow receive and transmit rates over the last 60 seconds. |

| Traceroute | Subnet Calculator |
| --- | --- |
| [![Traceroute displaying the single hop to the demonstration host](docs/screenshots/traceroute.png)](docs/screenshots/traceroute.png) | [![Subnet Calculator showing the mask, host range and broadcast address for a /26 network](docs/screenshots/subnet-calculator.png)](docs/screenshots/subnet-calculator.png) |
| Inspect each hop and its response times. | Enter a host and prefix to see the usable range, broadcast address and mask. |

## Other tools in the workspace

- **Network diagnostics** — Check reachability with Ping, look up DNS records, inspect the ARP table and active connections, or send a Wake-on-LAN packet.
- **Bluetooth discovery on Linux** — Inspect BLE advertisements, Classic devices and cached BlueZ records. Filter results and export to CSV or JSON. [BlueZ setup and supported modes](docs/bluetooth-scanner-fedora43.md)
- **System tools and Script Lab** — View system diagnostics and run saved scripts with their output alongside the editor. Windows also includes SFC and DISM tools. Running Python scripts from Script Lab requires an external Python interpreter.
- **Favorites and settings** — Save frequently used targets. Preferences and favorites are stored per user and survive executable upgrades. [Workspace and storage details](docs/workspace-update.md)

Use discovery and capture on networks you own or have permission to inspect. Some packet capture and system maintenance operations need elevated privileges.

## Run from source

Use **Python 3.11 or newer**. The source tree is at **1.11.0**, which adds the Windows background component profiles and includes fixes for reverse-DNS timeouts, scan cancellation and BlueZ device updates. [Changelog](CHANGELOG.md)

```sh
git clone https://github.com/ZodiacNor/NetToolsPro.git
cd NetToolsPro
```

**Linux.** The setup helper installs the system packages and creates a project virtual environment. [Linux installation guide](INSTALL-LINUX.md)

```sh
bash install.sh
.venv/bin/python nettools.py
```

To package the Linux executable, install PyInstaller in the same environment and run `.venv/bin/pyinstaller --clean -y NetToolsPro.bin.spec`. The build produces `dist/NetToolsPro.bin`.

**Windows (PowerShell).** Create a virtual environment and launch the app with its interpreter. For a packaged executable, follow the build instructions. [Windows build guide](docs/windows-build.md)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe nettools.py
```

Created by Bengt Simon Røch Dragseth. [MIT License](LICENSE)
