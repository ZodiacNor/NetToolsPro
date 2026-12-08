# Windows x64 build

The Windows distribution is a portable GUI executable. The local build produces `dist/NetToolsPro.exe`. Release assets use the name `NetToolsPro-windows-x64.exe`. The 1.11.0 RC 1 executable reports product version 1.11.0.

## Build on Windows

Install Windows CPython 3.11 or newer, then run:

```bat
build.bat --setup
build.bat
```

Set `NETTOOLS_PYTHON` to a Python executable when the launcher is not on PATH.
The environment is `.venv-windows`, separate from Linux `.venv`. Build dependencies
are pinned in `requirements-windows-build.txt`. Setup installs project dependencies;
the normal build runs tests and packages without upgrading dependencies.

The script uses `build/windows-pyinstaller` and `build/windows-staging`. It backs
up an existing Windows executable before replacing it, and preserves the Linux
binary and all existing release files. It no longer deletes `build/` or `dist/`.
The Windows spec uses the Windows tray backend and disables UPX.

## Local Wine verification

The project has an isolated `build/windows-wine` prefix containing Windows
CPython 3.13.15 at `C:\Python313`. It was seeded from the previously verified
Media Organizer toolchain, without changing that source prefix. User Wine
profiles and desktop associations were not changed.

```bash
bash build-windows-wine.sh setup
bash build-windows-wine.sh build
bash build-windows-wine.sh gui
```

The helper requires a prepared project-owned CPython prefix. It verifies its
private N: drive points to this project. Wine and CPython must already exist;
it does not install system packages.

## Verification

The 1.11.0 RC 1 build ran all three background component profiles on Windows 10 and Windows 11 virtual machines. See the release notes for the tested editions, recovery checks and hardware coverage. [1.11.0 RC 1 verification](releases/v1.11.0-rc.1.md)
