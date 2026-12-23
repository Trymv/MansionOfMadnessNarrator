#!/usr/bin/env sh
# Installs, updates and starts MoM Narrator.
#
# The app is copied to ~/.local/share/mom-narrator/app, replacing an older copy there, so running
# this file from a newly downloaded version is all an update takes. Settings live in
# ~/.config/mom-narrator and are never touched. Python packages are reinstalled only when
# requirements.txt changes. A launcher is added to the applications menu and the desktop.
set -e

SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALL_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/mom-narrator"
APP_DIR="$INSTALL_ROOT/app"
VENV_DIR="$INSTALL_ROOT/venv"
INSTALLED_REQUIREMENTS="$VENV_DIR/requirements.installed.txt"

# onnxruntime does not support Python 3.15 or newer. Tkinter, which draws the window, is a separate package
# on many systems.
is_usable_python() {
    "$1" -c 'import sys, tkinter, ensurepip; sys.exit(0 if (3, 9) <= sys.version_info[:2] <= (3, 14) else 1)' >/dev/null 2>&1
}

find_python() {
    for candidate in python3.14 python3.13 python3.12 python3.11 python3.10 python3.9 python3; do
        if is_usable_python "$candidate"; then
            echo "$candidate"
            return
        fi
    done
}

copy_app_files() {
    echo "Copying MoM Narrator to $APP_DIR ..."
    rm -rf "$APP_DIR"
    mkdir -p "$APP_DIR"
    tar -C "$SOURCE_DIR" \
        --exclude=.git --exclude=.venv --exclude=venv --exclude=__pycache__ --exclude=.pytest_cache \
        --exclude=voice_samples --exclude=screenshots --exclude=build --exclude=dist --exclude=bin --exclude=obj --exclude='*.pyc' \
        -cf - . | tar -C "$APP_DIR" -xf -
}

install_requirements() {
    python_command="$(find_python)"
    if [ -z "$python_command" ]; then
        echo "MoM Narrator needs Python 3.9 to 3.14 with its venv and tk packages. Newer versions of Python do not work yet."
        echo "On Ubuntu and similar systems, try:"
        echo "  sudo apt install python3 python3-venv python3-tk"
        echo "If your system's Python is newer than 3.14, see the Linux notes in the README."
        echo "You can keep a newer Python: both can be installed at the same time. Then run this file again."
        exit 1
    fi
    echo "Installing what MoM Narrator needs. This takes a few minutes the first time..."
    rm -rf "$VENV_DIR"
    "$python_command" -m venv "$VENV_DIR"
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    "$VENV_DIR/bin/python" -m pip install -r "$APP_DIR/requirements.txt"
    cp "$APP_DIR/requirements.txt" "$INSTALLED_REQUIREMENTS"
}

write_launcher() {
    cat > "$1" <<EOF
[Desktop Entry]
Type=Application
Name=MoM Narrator
Comment=Reads Mansions of Madness text aloud
Exec="$VENV_DIR/bin/python" -m mom_narrator
Path=$APP_DIR
Icon=$APP_DIR/assets/app_icon.png
Terminal=false
Categories=Game;Utility;
EOF
    chmod +x "$1"
}

create_launchers() {
    applications_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$applications_dir"
    write_launcher "$applications_dir/mom-narrator.desktop"
    desktop_dir="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
    if [ -d "$desktop_dir" ]; then
        write_launcher "$desktop_dir/mom-narrator.desktop"
        # GNOME only starts desktop launchers that are marked as trusted.
        gio set "$desktop_dir/mom-narrator.desktop" metadata::trusted true 2>/dev/null || true
    fi
}

if [ "$SOURCE_DIR" != "$APP_DIR" ]; then
    copy_app_files
fi
if [ ! -x "$VENV_DIR/bin/python" ] || ! cmp -s "$APP_DIR/requirements.txt" "$INSTALLED_REQUIREMENTS"; then
    install_requirements
fi
create_launchers
if [ "$1" != "--install-only" ]; then
    cd "$APP_DIR"
    exec "$VENV_DIR/bin/python" -m mom_narrator
fi
