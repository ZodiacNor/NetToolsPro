![NetTools Pro](docs/media/banner.webp)

# NetTools Pro

NetTools Pro brings network diagnostics and IP camera tools into one desktop app for Windows and Linux. A field technician can trace a connection, find a camera on the local network and open its feed alongside three others. A network administrator can use the same workspace to watch interface traffic or look up a subnet offline.

**[Download the latest stable release · v1.10.0](https://github.com/ZodiacNor/NetToolsPro/releases/tag/v1.10.0)** · [Screenshots](#screenshots) · [Run from source](#run-from-source)

## Download and run

| Platform | Portable download | Launch |
| --- | --- | --- |
| Windows x64 | [NetToolsPro-windows-x64.exe](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/NetToolsPro-windows-x64.exe) | Double-click the executable. |
| Linux x86_64 | [NetToolsPro-linux-x86_64.bin](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/NetToolsPro-linux-x86_64.bin) | Run the commands below in the download directory. |

```sh
chmod +x NetToolsPro-linux-x86_64.bin
./NetToolsPro-linux-x86_64.bin
```

The portable builds include Python. The Linux binary was built and tested on Fedora. To verify a download, compare its SHA-256 hash with the entry for its filename. [Release checksums](https://github.com/ZodiacNor/NetToolsPro/releases/download/v1.10.0/SHA256SUMS.txt) · [Release notes and platform checks](docs/releases/v1.10.0.md)

## Screenshots

These screenshots come from the **1.10.2 Linux build**, the version currently in the source tree. The downloadable release is **1.10.0**. The addresses and video feeds shown here belong to an isolated demonstration network.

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

Use **Python 3.11 or newer**. The source tree is at **1.10.2**, which includes fixes for reverse-DNS timeouts, scan cancellation and BlueZ device updates. [Changelog](CHANGELOG.md)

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
