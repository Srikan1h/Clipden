# ClipDen

**Everything you copy. One place to keep.**

ClipDen is a local-first clipboard manager for Linux. It keeps a searchable history of copied text, including code and multiline snippets, in a private SQLite database on your computer.

## Install on Ubuntu

When a packaged release is available:

1. Download the `ClipDen_<version>_amd64.deb` file from [GitHub Releases](https://github.com/Srikan1h/Clipden/releases).
2. Double-click the downloaded file.
3. Click **Install** in Ubuntu Software or App Center.
4. Open **ClipDen** from the Applications menu.

The Debian package includes the application, its Python runtime, Tk resources, bundled Bitcount Grid Double font and application assets. The current `.deb` targets recent Ubuntu x86-64 environments and has been verified on Ubuntu 26.04 LTS. Compatibility with older Ubuntu releases has not been verified and is not claimed. Ubuntu's package installer resolves the declared system dependencies, including `wl-clipboard`. No Python, pip, virtual environment or manual SQLite setup is needed to use an installed package.

> Packaged releases have not been published yet. Until one is available, ClipDen can be run from a developer checkout using the steps below.

## Features

- Capture copied text on X11 and Wayland compositors with event-based clipboard access. On GNOME Wayland, import the current text when ClipDen regains focus or by pressing **Import**; background polling can make Ubuntu Dock icons flicker.
- Search snippets by title and content, and filter by Clipboard or Manual source.
- Create, edit, copy and delete snippets.
- Store clipboard history in local SQLite with owner-only file permissions where supported.
- Use ClipDen offline, without an account, telemetry or cloud synchronization.

## Privacy and local storage

Clipboard history stays on your machine. By default, ClipDen stores it at:

```text
~/.local/share/clipden/clipden.db
```

If `XDG_DATA_HOME` is set, the database is stored under `$XDG_DATA_HOME/clipden/clipden.db`. An optional `CLIPDEN_DB_PATH` environment setting can choose another database path. Removing the Debian package does not delete the database or clipboard history.

## Uninstall

Use Ubuntu Software or App Center to remove ClipDen. Its local database remains in your home directory, including after package purge.

## Developer setup

### Run from source

Requirements: Python 3.10 or later, Tkinter, and `wl-clipboard` for Wayland clipboard integration.

```bash
sudo apt install python3 python3-venv python3-tk wl-clipboard
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
python main.py
```

### Tests

```bash
pip install pytest
pytest -v
```

### Build a Debian package

Build tools are only needed when packaging ClipDen, not when installing or using it:

```bash
pip install pyinstaller
./scripts/build_deb.sh
```

The script creates `dist/packages/ClipDen_<version>_amd64.deb`. See [packaging/README.md](packaging/README.md) for package details and release preparation. The package can be attached to a GitHub Release; this repository workflow does not publish releases automatically.
