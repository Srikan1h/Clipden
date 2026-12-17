# ClipDen – Linux Desktop Clipboard Manager

> **Tagline:** Everything you copy. One place to keep.

ClipDen is a lightweight, local-first, offline-capable open-source Linux desktop application built for Ubuntu (Wayland / X11) that automatically captures copied text, persists it locally in SQLite, and allows you to search, edit, delete, and retrieve previously copied snippets.

---

## Local-First Storage & Privacy

ClipDen stores all clipboard history locally on your machine using Python's built-in SQLite database.

- **Default database location:** `~/.local/share/clipden/clipden.db` (or `$XDG_DATA_HOME/clipden/clipden.db`).
- **Custom database location:** Set `CLIPDEN_DB_PATH` in your environment or `.env` file to override the default path.
- **Complete privacy:** Your clipboard history remains exclusively on your local machine. ClipDen has no account requirement, no cloud synchronization, no telemetry, and no remote transmission of clipboard data.

---

## Features

- **Automatic Clipboard Capture (Wayland & X11):**
  - Monitors the system clipboard in the background with minimal overhead.
  - Automatically captures copied text and persists it to local SQLite with source `clipboard`.
  - Automatically derives human-readable titles from the first few words or lines.
  - Preserves multiline text, source code snippets, and special characters.
  - Filters out consecutive duplicates and empty/whitespace-only copies.
  - Ignores non-text formats (images, audio, files).
  - Internal copy suppression: copying snippets within ClipDen does not trigger infinite capture loops.
  - Pause and resume monitoring anytime with a single click.

- **Manual Snippet Creation:**
  - Dedicated modal dialog with inline validation (ensures non-empty title and content).
  - Saved with source marked as `manual` and tracked with UTC timestamps.

- **Browsing & Management:**
  - Real-time search by keyword across titles and content.
  - Filter by source (`All`, `Clipboard`, `Manual`).
  - Snippets ordered newest first.
  - Full details view with monospaced code viewer, metadata badges, and formatted local timestamps.
  - Edit existing titles and content with `updated_at` tracking.
  - Delete with safety confirmation dialog.
  - One-click "Copy to Clipboard" with toast confirmation.

- **Local SQLite Backend:**
  - Zero-config embedded SQLite storage with WAL mode enabled.
  - Automatically initializes schema and indexes on first launch.
  - Restrictive owner-only permissions (`0700` directory, `0600` database file) where supported.

---

## Technology Stack

- **GUI Framework:** Python 3 + Tkinter / ttk (styled with Ubuntu modern theme)
- **Backend / Storage:** Python built-in `sqlite3`
- **Clipboard Management:** `wl-clipboard` (`wl-paste`, `wl-copy`) and `pyperclip`
- **Concurrency:** Python `threading` with thread-safe `queue.Queue` for UI dispatch and background persistence
- **Configuration:** `python-dotenv`
- **Testing:** `pytest` unit and integration test suite

---

## Installation & Setup

### 1. Prerequisites (Ubuntu Linux)

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-tk wl-clipboard
```

### 2. Optional Configuration

ClipDen works out of the box with no configuration required. To customize the database location or clipboard polling interval, create a `.env` file in the project root (or `~/.config/clipden/config.env`):

```bash
cp .env.example .env
```

Available options:

```env
# Optional custom path for the SQLite database (defaults to ~/.local/share/clipden/clipden.db)
# CLIPDEN_DB_PATH=~/.local/share/clipden/clipden.db
CLIPBOARD_POLL_INTERVAL=0.35
```

### 3. Setup Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
pip install pytest
```

---

## Running ClipDen

Use the included launcher script:

```bash
./run_clipden.sh
```

Or run via Python directly:

```bash
./.venv/bin/python main.py
```

### Desktop Entry

To integrate ClipDen into your Ubuntu Application menu:

```bash
cp clipden.desktop ~/.local/share/applications/
update-desktop-database ~/.local/share/applications/
```

---

## Running Tests

Run the test suite:

```bash
./.venv/bin/pytest -v
```
