#!/bin/sh
# Installs, updates and starts MoM Narrator on a Mac.
#
# The app is copied to ~/Library/Application Support/mom-narrator/app, replacing an older copy there, so running
# this file from a newly downloaded version is all an update takes. Settings and voices live next to it and are
# never touched. Python packages are reinstalled only when requirements.txt changes. "MoM Narrator.command" is
# put on the desktop to start the app with. With --install-only the app is not started.
set -e

SOURCE_DIR="$(cd "$(dirname "$0")" && pwd)"
INSTALL_ROOT="$HOME/Library/Application Support/mom-narrator"
APP_DIR="$INSTALL_ROOT/app"
VENV_DIR="$INSTALL_ROOT/venv"
INSTALLED_REQUIREMENTS="$VENV_DIR/requirements.installed.txt"
LAUNCHER="$HOME/Desktop/MoM Narrator.command"
PYTHON_DOWNLOAD_PAGE="https://www.python.org/downloads/release/python-31210/"

# onnxruntime has nothing for Python 3.14 on Intel Macs, 3.12 is the newest one tested on a Mac, and the Tk 8.5 in Apple's own Python cannot draw the window.
is_usable_python() {
    "$1" -c 'import sys, tkinter; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) and tkinter.TkVersion >= 8.6 else 1)' >/dev/null 2>&1
}

find_python() {
    for version in 3.12 3.11 3.10; do
        for candidate in "python$version" "/Library/Frameworks/Python.framework/Versions/$version/bin/python$version" \
                "/opt/homebrew/bin/python$version" "/usr/local/bin/python$version"; do
            if is_usable_python "$candidate"; then
                echo "$candidate"
                return
            fi
        done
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
        echo "MoM Narrator needs Python 3.12. Download the macOS installer from:"
        echo "  $PYTHON_DOWNLOAD_PAGE"
        echo "Install it and run this file again."
        exit 1
    fi
    echo "Installing what MoM Narrator needs. This takes a few minutes the first time..."
    rm -rf "$VENV_DIR"
    "$python_command" -m venv "$VENV_DIR"
    "$VENV_DIR/bin/python" -m pip install --upgrade pip
    # Only ready-made packages: on an older macOS, pip would otherwise build the newest OpenCV itself for hours.
    "$VENV_DIR/bin/python" -m pip install --only-binary :all: -r "$APP_DIR/requirements.txt"
    cp "$APP_DIR/requirements.txt" "$INSTALLED_REQUIREMENTS"
}

create_launcher() {
    if [ -d "$HOME/Desktop" ]; then
        cat > "$LAUNCHER" <<EOF
#!/bin/sh
cd "$APP_DIR" && exec "$VENV_DIR/bin/python" -m mom_narrator
EOF
        chmod +x "$LAUNCHER"
    fi
}

if [ "$SOURCE_DIR" != "$APP_DIR" ]; then
    copy_app_files
fi
if [ ! -x "$VENV_DIR/bin/python" ] || ! cmp -s "$APP_DIR/requirements.txt" "$INSTALLED_REQUIREMENTS"; then
    install_requirements
fi
create_launcher
if [ "$1" != "--install-only" ]; then
    cd "$APP_DIR"
    exec "$VENV_DIR/bin/python" -m mom_narrator
fi
