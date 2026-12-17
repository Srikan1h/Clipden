# Debian package maintenance

The end-user installation steps are in the root [README](../README.md). This document covers package construction and verification.

## Package layout

The `amd64` package installs the self-contained PyInstaller application at `/opt/clipden`, a command wrapper at `/usr/bin/clipden`, the desktop entry at `/usr/share/applications/clipden.desktop`, and SVG/PNG icons in the hicolor icon theme. The bundled `assets/fonts/BitcountGridDouble-Regular.ttf` is included in the application payload.

The version is read from `clipden/__init__.py` and synchronized into Debian metadata and the filename `ClipDen_<version>_amd64.deb`. The current `.deb` targets recent Ubuntu x86-64 environments and has been verified on Ubuntu 26.04 LTS; compatibility with older Ubuntu releases has not been verified and is not claimed. Runtime dependencies are `libc6 (>= 2.42)` and `wl-clipboard`; Python packages, Tcl/Tk resources, SQLite and application assets are bundled. The `wl-clipboard` dependency is declared because the application uses `wl-paste`/`wl-copy` where available; its code falls back to `pyperclip` when those tools are unavailable.

Package removal only removes package-owned system files. It does not run any command that deletes user files. The SQLite database remains at `~/.local/share/clipden/clipden.db` (or under `$XDG_DATA_HOME`) after removal or purge.

## Build

On an Ubuntu 26.04 LTS amd64 build host, install the source-build prerequisites and set up the project environment:

```bash
sudo apt install python3 python3-venv python3-tk binutils dpkg-dev
python3 -m venv .venv
source .venv/bin/activate
pip install -e . pyinstaller
./scripts/build_deb.sh
```

The build script uses temporary directories for PyInstaller and Debian staging, leaving the shared `build/` tree alone. The resulting package is written to `dist/packages/`. It does not publish a GitHub Release; attach the built `.deb` to a release only as a separately authorized release action.

## Inspect the package

```bash
dpkg-deb --info dist/packages/ClipDen_*_amd64.deb
dpkg-deb --contents dist/packages/ClipDen_*_amd64.deb
```

For an installation test, use a disposable Debian/Ubuntu system or VM. Do not use `dpkg -i` on a developer's workstation solely to validate the package.
