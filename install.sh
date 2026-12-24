#!/usr/bin/env bash
# Install mosaic-term, helper scripts, desktop launcher, and default configs into $HOME.
set -euo pipefail

if [[ -z "${HOME:-}" ]]; then
    echo "error: HOME is not set" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
CONFIG_DIR="$HOME/.config/mosaic-term"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
APP_DIR="$HOME/.local/share/applications"

# --------------------------------------------------------- dependency check --
missing_req=()

if ! command -v python3 >/dev/null 2>&1; then
    missing_req+=(python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-vte-2.91 python3-yaml)
else
    if ! python3 -c 'import gi' >/dev/null 2>&1; then
        missing_req+=(python3-gi)
    else
        python3 -c 'import gi; gi.require_version("Gtk","3.0"); gi.require_version("Gdk","3.0"); gi.require_version("GdkPixbuf","2.0"); from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango' >/dev/null 2>&1 \
            || missing_req+=(gir1.2-gtk-3.0)
        python3 -c 'import gi; gi.require_version("Vte","2.91"); from gi.repository import Vte' >/dev/null 2>&1 \
            || missing_req+=(gir1.2-vte-2.91)
    fi
    python3 -c 'import cairo' >/dev/null 2>&1 || missing_req+=(python3-gi-cairo)
    python3 -c 'import yaml' >/dev/null 2>&1 || missing_req+=(python3-yaml)
fi

command -v git >/dev/null 2>&1 || missing_req+=(git)

if [[ ${#missing_req[@]} -gt 0 ]]; then
    echo "mosaic-term: missing required system packages: ${missing_req[*]}" >&2
    echo "Install them on Ubuntu/Debian with:" >&2
    printf '  sudo apt update && sudo apt install -y %s\n' "${missing_req[*]}" >&2
    exit 1
fi

# Optional runtime packages (non-fatal hints)
missing_opt_pkgs=()
missing_opt_notes=()

if ! python3 -c 'import gi; gi.require_version("WebKit2","4.0"); from gi.repository import WebKit2' >/dev/null 2>&1 \
    && ! python3 -c 'import gi; gi.require_version("WebKit2","4.1"); from gi.repository import WebKit2' >/dev/null 2>&1; then
    webkit=gir1.2-webkit2-4.0           # Ubuntu 24.04 and newer only have 4.1
    if apt-cache show gir1.2-webkit2-4.1 >/dev/null 2>&1; then webkit=gir1.2-webkit2-4.1; fi
    missing_opt_pkgs+=("$webkit")
    missing_opt_notes+=("  - $webkit  (Blackboard live Markdown view)")
fi
if ! python3 -c 'import gi; gi.require_version("GdkPixbuf","2.0"); from gi.repository import GdkPixbuf; GdkPixbuf.PixbufLoader.new_with_type("svg")' >/dev/null 2>&1; then
    missing_opt_pkgs+=(librsvg2-common)
    missing_opt_notes+=("  - librsvg2-common     (icons)")
fi
if ! command -v pandoc >/dev/null 2>&1; then
    missing_opt_pkgs+=(pandoc)
    missing_opt_notes+=("  - pandoc              (Blackboard Markdown rendering)")
fi
if [[ ! -d /usr/share/javascript/katex ]]; then
    missing_opt_pkgs+=(libjs-katex)
    missing_opt_notes+=("  - libjs-katex         (Blackboard LaTeX math rendering)")
fi
if ! command -v latexmk >/dev/null 2>&1; then
    missing_opt_pkgs+=(latexmk)
    missing_opt_notes+=("  - latexmk             (Paper mode LaTeX compilation)")
fi
if ! command -v pdfinfo >/dev/null 2>&1 || ! command -v pdftoppm >/dev/null 2>&1; then
    missing_opt_pkgs+=(poppler-utils)
    missing_opt_notes+=("  - poppler-utils       (Paper mode PDF viewer)")
fi
if ! command -v notify-send >/dev/null 2>&1; then
    missing_opt_pkgs+=(libnotify-bin)
    missing_opt_notes+=("  - libnotify-bin       (desktop notifications when unfocused)")
fi
if ! command -v xdg-open >/dev/null 2>&1; then
    missing_opt_pkgs+=(xdg-utils)
    missing_opt_notes+=("  - xdg-utils           (Ctrl+click URLs and external folders)")
fi

if [[ ${#missing_opt_pkgs[@]} -gt 0 ]]; then
    echo "Optional packages not installed (core mosaic-term works without them):"
    printf '%s\n' "${missing_opt_notes[@]}"
    printf '  Optional apt command: sudo apt install -y %s\n' "${missing_opt_pkgs[*]}"
fi

# ------------------------------------------------------- install executables --
mkdir -p "$BIN_DIR"

for prog in mosaic-term mosaic-signal mosaic-claude-statusline; do
    src="$SCRIPT_DIR/bin/$prog"
    if [[ ! -f "$src" ]]; then
        echo "error: missing source script: $src" >&2
        exit 1
    fi
    install -m 755 "$src" "$BIN_DIR/$prog"
    echo "installed: $BIN_DIR/$prog"
done

ln -sf mosaic-term "$BIN_DIR/mosaic"
echo "linked:    $BIN_DIR/mosaic -> mosaic-term"

# -------------------------------------------------- install icon & .desktop --
ICON_SRC="$SCRIPT_DIR/docs/figures/logo.svg"
if [[ -f "$ICON_SRC" ]]; then
    mkdir -p "$ICON_DIR"
    install -m 644 "$ICON_SRC" "$ICON_DIR/mosaic-term.svg"
    echo "installed: $ICON_DIR/mosaic-term.svg"
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
    fi
else
    echo "warning: icon not found at $ICON_SRC (skipping icon install)" >&2
fi

mkdir -p "$APP_DIR"
DESKTOP_FILE="$APP_DIR/mosaic-term.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Mosaic
Comment=Tiled terminal grid for AI coding agents
Exec="$BIN_DIR/mosaic-term"
Icon=mosaic-term
StartupWMClass=mosaic-term
Terminal=false
Categories=System;TerminalEmulator;Development;
EOF
chmod 644 "$DESKTOP_FILE"
echo "installed: $DESKTOP_FILE"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

# --------------------------------------------- install config (no overwrite) --
installed_cfg=0
kept_cfg=0

copy_if_missing() {
    local src="$1"
    local dst="$2"
    mkdir -p "$(dirname "$dst")"
    if [[ -e "$dst" || -L "$dst" ]]; then
        echo "kept:      $dst (already exists)"
        kept_cfg=$((kept_cfg + 1))
    else
        install -m 644 "$src" "$dst"
        echo "installed: $dst"
        installed_cfg=$((installed_cfg + 1))
    fi
}

shopt -s nullglob

for f in "$SCRIPT_DIR/config/"*.md; do
    copy_if_missing "$f" "$CONFIG_DIR/$(basename "$f")"
done

for f in "$SCRIPT_DIR/config/layouts/"*.yaml; do
    copy_if_missing "$f" "$CONFIG_DIR/layouts/$(basename "$f")"
done

shopt -u nullglob

echo "config summary: $installed_cfg installed, $kept_cfg existing kept"

# ----------------------------------------------------------------- PATH hint --
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not in your PATH."
        echo "Add this line to ~/.bashrc or ~/.profile and open a new shell:"
        echo '  export PATH="$HOME/.local/bin:$PATH"'
        ;;
esac

echo ""
echo "mosaic-term installation complete. Run 'mosaic-term' (or 'mosaic') to start."
