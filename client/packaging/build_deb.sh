#!/usr/bin/env bash
# Упаковывает уже собранный PyInstaller onedir-каталог в Debian-пакет.
# Использование: ./packaging/build_deb.sh dist/TaskTrackingClient dist

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
CLIENT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="${1:-$CLIENT_DIR/dist/TaskTrackingClient}"
OUTPUT_DIR="${2:-$CLIENT_DIR/dist}"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "Ошибка: команда dpkg-deb не найдена." >&2
    exit 1
fi
if ! command -v readelf >/dev/null 2>&1; then
    echo "Ошибка: для определения минимальной версии glibc нужен readelf." >&2
    exit 1
fi
if [[ ! -d "$DIST_DIR" || ! -f "$DIST_DIR/TaskTrackingClient" ]]; then
    echo "Ошибка: ожидается PyInstaller-каталог с файлом TaskTrackingClient: $DIST_DIR" >&2
    exit 1
fi

HOST_ARCH="$(dpkg --print-architecture 2>/dev/null || true)"
if [[ "$HOST_ARCH" != "amd64" ]]; then
    echo "Ошибка: текущая сборка поддерживает только amd64 (получено: ${HOST_ARCH:-unknown})." >&2
    exit 1
fi
if ! file "$DIST_DIR/TaskTrackingClient" | grep -q 'ELF 64-bit.*x86-64'; then
    echo "Ошибка: бинарник TaskTrackingClient не является 64-битным x86-64 ELF." >&2
    exit 1
fi

VERSION="$(sed -n 's/^version = "\([^"]*\)"/\1/p' "$CLIENT_DIR/pyproject.toml" | head -n 1)"
if [[ -z "$VERSION" ]]; then
    echo "Ошибка: версия не найдена в $CLIENT_DIR/pyproject.toml" >&2
    exit 1
fi

ARCH="amd64"
PACKAGE_NAME="task-tracking-client"
MAX_GLIBC="$(find "$DIST_DIR" -type f \( -name '*.so*' -o -perm -0100 \) -print0 \
    | while IFS= read -r -d '' file; do
        readelf --version-info "$file" 2>/dev/null \
            | grep -oE 'GLIBC_[0-9]+(\.[0-9]+)+' || true
    done \
    | sed 's/^GLIBC_//' | sort -V | tail -n 1)"
if [[ -z "$MAX_GLIBC" ]]; then
    echo "Ошибка: не удалось определить требование glibc из собранных ELF-файлов." >&2
    exit 1
fi
PACKAGE_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/task-tracking-client-deb.XXXXXX")"
trap 'rm -rf "$PACKAGE_ROOT"' EXIT

install -d -m 0755 \
    "$PACKAGE_ROOT/DEBIAN" \
    "$PACKAGE_ROOT/usr/lib/$PACKAGE_NAME" \
    "$PACKAGE_ROOT/usr/bin" \
    "$PACKAGE_ROOT/usr/share/applications" \
    "$PACKAGE_ROOT/usr/share/doc/$PACKAGE_NAME"
cp -a "$DIST_DIR/." "$PACKAGE_ROOT/usr/lib/$PACKAGE_NAME/"
chmod 0755 "$PACKAGE_ROOT/usr/lib/$PACKAGE_NAME/TaskTrackingClient"
install -m 0644 "$CLIENT_DIR/CLIENT.md" "$PACKAGE_ROOT/usr/share/doc/$PACKAGE_NAME/CLIENT.md"

cat > "$PACKAGE_ROOT/usr/bin/$PACKAGE_NAME" <<'LAUNCHER'
#!/bin/sh
set -eu
exec /usr/lib/task-tracking-client/TaskTrackingClient "$@"
LAUNCHER
chmod 0755 "$PACKAGE_ROOT/usr/bin/$PACKAGE_NAME"

cat > "$PACKAGE_ROOT/DEBIAN/control" <<CONTROL
Package: $PACKAGE_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: Максим Белых <belyhm659@gmail.com>
Description: Клиент системы учёта выполнения задач
 Тонкий десктоп-клиент системы учёта задач сотрудников.
Depends: libc6 (>= $MAX_GLIBC), libatomic1, libegl1, libfontconfig1, libfreetype6, libglib2.0-0, libgl1, libwayland-client0, libwayland-cursor0, libx11-6, libx11-xcb1, libxkbcommon0, libxkbcommon-x11-0, libxcb1, libxcb-cursor0, libxcb-glx0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-render0, libxcb-shape0, libxcb-shm0, libxcb-sync1, libxcb-util1, libxcb-xfixes0, libxcb-xkb1, libdbus-1-3, libexpat1, libffi8, libpng16-16 | libpng16-16t64, libbrotli1, libsystemd0, libzstd1
CONTROL

cat > "$PACKAGE_ROOT/usr/share/applications/$PACKAGE_NAME.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Учёт выполнения задач
Comment=Клиент системы учёта задач сотрудников
Exec=$PACKAGE_NAME
Terminal=false
Categories=Office;ProjectManagement;
DESKTOP

mkdir -p "$OUTPUT_DIR"
OUTPUT_PATH="$OUTPUT_DIR/${PACKAGE_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$PACKAGE_ROOT" "$OUTPUT_PATH" >/dev/null
printf 'Создан пакет: %s\n' "$OUTPUT_PATH"
