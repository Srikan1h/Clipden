#!/usr/bin/env bash
# Build a self-contained amd64 Debian package for ClipDen.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PYINSTALLER="$PROJECT_ROOT/.venv/bin/pyinstaller"

VERSION="$(sed -n 's/^__version__ = "\([^"]*\)"$/\1/p' "$PROJECT_ROOT/clipden/__init__.py")"
if [[ -z "$VERSION" ]]; then
    echo "Could not determine ClipDen version from clipden/__init__.py" >&2
    exit 1
fi
if [[ ! -x "$PYINSTALLER" ]]; then
    echo "PyInstaller not found at $PYINSTALLER. Install the project build environment first." >&2
    exit 1
fi
if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "dpkg-deb is required to build the Debian package." >&2
    exit 1
fi

PACKAGE_NAME="ClipDen"
ARCH="amd64"
DEB_FILENAME="${PACKAGE_NAME}_${VERSION}_${ARCH}.deb"
OUTPUT_DIR="$PROJECT_ROOT/dist/packages"
TEMP_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/clipden-deb-build.XXXXXX")"
trap 'rm -rf "$TEMP_ROOT"' EXIT

echo "=== Building ClipDen v${VERSION} Debian Package ==="
cd "$PROJECT_ROOT"

echo "[1/4] Building isolated PyInstaller bundle..."
"$PYINSTALLER" --noconfirm --clean \
    --distpath "$TEMP_ROOT/pyinstaller-dist" \
    --workpath "$TEMP_ROOT/pyinstaller-work" \
    "$PROJECT_ROOT/packaging/clipden.spec"

echo "[2/4] Assembling Debian filesystem..."
STAGING_DIR="$TEMP_ROOT/staging"
INSTALL_OPT_DIR="$STAGING_DIR/opt/clipden"
DEBIAN_DIR="$STAGING_DIR/DEBIAN"
mkdir -p \
    "$INSTALL_OPT_DIR" \
    "$STAGING_DIR/usr/bin" \
    "$STAGING_DIR/usr/share/applications" \
    "$STAGING_DIR/usr/share/icons/hicolor/scalable/apps" \
    "$STAGING_DIR/usr/share/icons/hicolor/128x128/apps" \
    "$DEBIAN_DIR"

cp -a "$TEMP_ROOT/pyinstaller-dist/clipden/." "$INSTALL_OPT_DIR/"
rm -f "$INSTALL_OPT_DIR/.env" "$INSTALL_OPT_DIR/.env."*
install -m 755 "$PROJECT_ROOT/packaging/debian/clipden-launcher" "$STAGING_DIR/usr/bin/clipden"
install -m 644 "$PROJECT_ROOT/packaging/debian/clipden.desktop" "$STAGING_DIR/usr/share/applications/clipden.desktop"
install -m 644 "$PROJECT_ROOT/assets/clipden.svg" "$STAGING_DIR/usr/share/icons/hicolor/scalable/apps/clipden.svg"
install -m 644 "$PROJECT_ROOT/assets/clipden-128.png" "$STAGING_DIR/usr/share/icons/hicolor/128x128/apps/clipden.png"
install -m 644 "$PROJECT_ROOT/packaging/debian/control" "$DEBIAN_DIR/control"
install -m 755 "$PROJECT_ROOT/packaging/debian/postinst" "$DEBIAN_DIR/postinst"
install -m 755 "$PROJECT_ROOT/packaging/debian/postrm" "$DEBIAN_DIR/postrm"

# Keep Debian metadata synchronized with the application version.
sed -i "s/^Version: .*/Version: ${VERSION}/" "$DEBIAN_DIR/control"
INSTALLED_SIZE="$(du -sk "$STAGING_DIR" | cut -f1)"
sed -i "/^Architecture:/a Installed-Size: ${INSTALLED_SIZE}" "$DEBIAN_DIR/control"

echo "[3/4] Building Debian package..."
mkdir -p "$OUTPUT_DIR"
PACKAGE_TMP="$OUTPUT_DIR/.${DEB_FILENAME}.tmp"
dpkg-deb --root-owner-group --build "$STAGING_DIR" "$PACKAGE_TMP"
mv -f "$PACKAGE_TMP" "$OUTPUT_DIR/$DEB_FILENAME"

echo "[4/4] Package created:"
ls -lh "$OUTPUT_DIR/$DEB_FILENAME"
echo "=== Build Complete ==="
