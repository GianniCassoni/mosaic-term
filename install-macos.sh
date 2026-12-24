#!/usr/bin/env bash
# EXPERIMENTAL: Install mosaic-term, helper scripts, optional launcher, and
# default configs into $HOME on macOS (Bash 3.2+ and BSD userland compatible).
#
# This script never runs sudo, brew install, or pip install automatically.
set -euo pipefail

if [ -z "${HOME:-}" ]; then
    echo "error: HOME is not set" >&2
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="$HOME/.local/bin"
CONFIG_DIR="$HOME/.config/mosaic-term"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
APPS_DIR="$HOME/Applications"

echo "Note: macOS support for mosaic-term is EXPERIMENTAL (not yet tried by a person on a Mac)."
echo ""

# ------------------------------------------------------- Homebrew detection --
BREW_BIN=""
if command -v brew >/dev/null 2>&1; then
    BREW_BIN="$(command -v brew)"
elif [ -x /opt/homebrew/bin/brew ]; then
    BREW_BIN="/opt/homebrew/bin/brew"
elif [ -x /usr/local/bin/brew ]; then
    BREW_BIN="/usr/local/bin/brew"
fi

if [ -z "$BREW_BIN" ]; then
    echo "error: Homebrew is not installed or not found." >&2
    echo "Install Homebrew from https://brew.sh and then re-run this script." >&2
    exit 1
fi

BREW_PREFIX=""
if BREW_PREFIX="$("$BREW_BIN" --prefix 2>/dev/null)" && [ -n "$BREW_PREFIX" ]; then
    :
else
    BREW_PREFIX="$(cd "$(dirname "$BREW_BIN")/.." && pwd)"
fi

# Prefer Homebrew's Python so pygobject3/gi bindings are found.
PYTHON_BIN=""
if [ -x "$BREW_PREFIX/bin/python3" ]; then
    PYTHON_BIN="$BREW_PREFIX/bin/python3"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
fi

# Point GObject Introspection at Homebrew's typelibs during checks.
if [ -d "$BREW_PREFIX/lib/girepository-1.0" ]; then
    if [ -n "${GI_TYPELIB_PATH:-}" ]; then
        GI_TYPELIB_PATH="$BREW_PREFIX/lib/girepository-1.0:$GI_TYPELIB_PATH"
    else
        GI_TYPELIB_PATH="$BREW_PREFIX/lib/girepository-1.0"
    fi
    export GI_TYPELIB_PATH
fi
if [ -d "$BREW_PREFIX/share" ]; then
    if [ -n "${XDG_DATA_DIRS:-}" ]; then
        XDG_DATA_DIRS="$BREW_PREFIX/share:$XDG_DATA_DIRS"
    else
        XDG_DATA_DIRS="$BREW_PREFIX/share"
    fi
    export XDG_DATA_DIRS
fi

# --------------------------------------------------------- dependency check --
missing_brew=()
missing_pyyaml=0
missing_details=()

add_missing_brew() {
    local pkg="$1"
    local existing
    if [ "${#missing_brew[@]}" -gt 0 ]; then
        for existing in "${missing_brew[@]}"; do
            if [ "$existing" = "$pkg" ]; then
                return 0
            fi
        done
    fi
    missing_brew+=("$pkg")
}

if [ -z "$PYTHON_BIN" ]; then
    add_missing_brew "python@3"
    add_missing_brew "gtk+3"
    add_missing_brew "vte3"
    add_missing_brew "gobject-introspection"
    add_missing_brew "pygobject3"
    add_missing_brew "py3cairo"
    missing_pyyaml=1
    missing_details+=("  - python3 (and GTK 3 / VTE 2.91 / PyGObject 3 / PyYAML bindings)")
else
    if ! "$PYTHON_BIN" -c 'import gi' >/dev/null 2>&1; then
        add_missing_brew "gobject-introspection"
        add_missing_brew "pygobject3"
        missing_details+=("  - Python gi module (pygobject3)")
    else
        if ! "$PYTHON_BIN" -c 'import gi; gi.require_version("Gtk","3.0"); gi.require_version("Gdk","3.0"); gi.require_version("GdkPixbuf","2.0"); from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango' >/dev/null 2>&1; then
            add_missing_brew "gtk+3"
            add_missing_brew "gobject-introspection"
            missing_details+=("  - GTK 3.0 introspection bindings (gtk+3)")
        fi
        if ! "$PYTHON_BIN" -c 'import gi; gi.require_version("Vte","2.91"); from gi.repository import Vte' >/dev/null 2>&1; then
            add_missing_brew "vte3"
            add_missing_brew "gobject-introspection"
            missing_details+=("  - VTE 2.91 introspection bindings (vte3)")
        fi
    fi

    if ! "$PYTHON_BIN" -c 'import cairo' >/dev/null 2>&1; then
        add_missing_brew "py3cairo"
        missing_details+=("  - Python cairo bindings (py3cairo)")
    fi

    if ! "$PYTHON_BIN" -c 'import yaml' >/dev/null 2>&1; then
        missing_pyyaml=1
        missing_details+=("  - Python yaml module (PyYAML)")
    fi
fi

if ! command -v git >/dev/null 2>&1; then
    add_missing_brew "git"
    missing_details+=("  - git")
fi

if [ "${#missing_brew[@]}" -gt 0 ] || [ "$missing_pyyaml" -eq 1 ]; then
    echo "mosaic-term: missing required dependencies:" >&2
    if [ "${#missing_details[@]}" -gt 0 ]; then
        printf '%s\n' "${missing_details[@]}" >&2
    fi
    echo "" >&2
    if [ "${#missing_brew[@]}" -gt 0 ]; then
        echo "Install the missing Homebrew packages with:" >&2
        printf '  brew install %s\n' "${missing_brew[*]}" >&2
    fi
    if [ "$missing_pyyaml" -eq 1 ]; then
        echo "Install PyYAML (Homebrew disabled/removed the pyyaml formula from homebrew/core):" >&2
        if [ -n "$PYTHON_BIN" ]; then
            printf '  "%s" -m pip install --user --break-system-packages PyYAML\n' "$PYTHON_BIN" >&2
        else
            echo "  python3 -m pip install --user --break-system-packages PyYAML" >&2
        fi
        echo "  (Alternatively, install PyYAML inside a virtual environment; 'brew install libyaml' is optional.)" >&2
    fi
    echo "" >&2
    echo "Re-run this script after installing the dependencies." >&2
    exit 1
fi

# Optional runtime packages (non-fatal hints)
missing_opt_notes=()
missing_opt_brew=()

if ! command -v pandoc >/dev/null 2>&1; then
    missing_opt_brew+=("pandoc")
    missing_opt_notes+=("  - pandoc   (Blackboard Markdown rendering: brew install pandoc)")
fi
if ! command -v latexmk >/dev/null 2>&1; then
    missing_opt_brew+=("texlive")
    missing_opt_notes+=("  - latexmk  (Paper mode LaTeX compilation: brew install texlive)")
fi
if ! command -v pdfinfo >/dev/null 2>&1 || ! command -v pdftoppm >/dev/null 2>&1; then
    missing_opt_brew+=("poppler")
    missing_opt_notes+=("  - poppler  (Paper mode PDF viewer: brew install poppler)")
fi

if [ "${#missing_opt_notes[@]}" -gt 0 ]; then
    echo "Optional packages not installed (core mosaic-term works without them):"
    printf '%s\n' "${missing_opt_notes[@]}"
    printf '  Optional brew command: brew install %s\n' "${missing_opt_brew[*]}"
fi
echo "Note: Blackboard WebKit2 live view is Linux-only and is not available on macOS."
echo ""

# ------------------------------------------------------- install executables --
mkdir -p "$BIN_DIR"

for prog in mosaic-term mosaic-signal mosaic-claude-statusline; do
    src="$SCRIPT_DIR/bin/$prog"
    if [ ! -f "$src" ]; then
        echo "error: missing source script: $src" >&2
        exit 1
    fi
    cp "$src" "$BIN_DIR/$prog"
    chmod 755 "$BIN_DIR/$prog"
    echo "installed: $BIN_DIR/$prog"
done

ln -sf mosaic-term "$BIN_DIR/mosaic"
echo "linked:    $BIN_DIR/mosaic -> mosaic-term"

# -------------------------------------------------------------- install icon --
ICON_SRC="$SCRIPT_DIR/docs/figures/logo.svg"
if [ -f "$ICON_SRC" ]; then
    mkdir -p "$ICON_DIR"
    cp "$ICON_SRC" "$ICON_DIR/mosaic-term.svg"
    chmod 644 "$ICON_DIR/mosaic-term.svg"
    echo "installed: $ICON_DIR/mosaic-term.svg"
else
    echo "warning: icon not found at $ICON_SRC (skipping icon install)" >&2
fi

# --------------------------------------------- install config (no overwrite) --
installed_cfg=0
kept_cfg=0

copy_if_missing() {
    local src="$1"
    local dst="$2"
    mkdir -p "$(dirname "$dst")"
    if [ -e "$dst" ] || [ -L "$dst" ]; then
        echo "kept:      $dst (already exists)"
        kept_cfg=$((kept_cfg + 1))
    else
        cp "$src" "$dst"
        chmod 644 "$dst"
        echo "installed: $dst"
        installed_cfg=$((installed_cfg + 1))
    fi
}

shopt -s nullglob

for f in "$SCRIPT_DIR/config/"*.md; do
    [ -f "$f" ] || continue
    copy_if_missing "$f" "$CONFIG_DIR/$(basename "$f")"
done

for f in "$SCRIPT_DIR/config/layouts/"*.yaml; do
    [ -f "$f" ] || continue
    copy_if_missing "$f" "$CONFIG_DIR/layouts/$(basename "$f")"
done

for f in "$SCRIPT_DIR/config/graphs/"*.json; do
    [ -f "$f" ] || continue
    copy_if_missing "$f" "$CONFIG_DIR/graphs/$(basename "$f")"
done

shopt -u nullglob

echo "config summary: $installed_cfg installed, $kept_cfg existing kept"

# ------------------------------------------------- optional macOS launcher --
LAUNCHER="$APPS_DIR/Mosaic.command"
if [ -e "$LAUNCHER" ] || [ -L "$LAUNCHER" ]; then
    echo "kept:      $LAUNCHER (already exists)"
else
    mkdir -p "$APPS_DIR"
    cat > "$LAUNCHER" <<'EOF'
#!/usr/bin/env bash
# EXPERIMENTAL macOS launcher for mosaic-term.
set -euo pipefail

BREW_PREFIX=""
if command -v brew >/dev/null 2>&1; then
    BREW_PREFIX="$(brew --prefix 2>/dev/null || true)"
elif [ -d /opt/homebrew ]; then
    BREW_PREFIX="/opt/homebrew"
elif [ -d /usr/local ]; then
    BREW_PREFIX="/usr/local"
fi

PATH="$HOME/.local/bin${PATH:+:$PATH}"
if [ -n "$BREW_PREFIX" ]; then
    PATH="$BREW_PREFIX/bin:$BREW_PREFIX/sbin:$PATH"
    if [ -d "$BREW_PREFIX/lib/girepository-1.0" ]; then
        GI_TYPELIB_PATH="$BREW_PREFIX/lib/girepository-1.0${GI_TYPELIB_PATH:+:$GI_TYPELIB_PATH}"
        export GI_TYPELIB_PATH
    fi
    if [ -d "$BREW_PREFIX/share" ]; then
        XDG_DATA_DIRS="$BREW_PREFIX/share${XDG_DATA_DIRS:+:$XDG_DATA_DIRS}"
        export XDG_DATA_DIRS
    fi
fi
export PATH

exec "$HOME/.local/bin/mosaic-term" "$@"
EOF
    chmod 755 "$LAUNCHER"
    echo "installed: $LAUNCHER"
fi

# ----------------------------------------------------------------- PATH hint --
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not in your PATH."
        echo "Add this line to ~/.zshrc and open a new shell:"
        echo '  export PATH="$HOME/.local/bin:$PATH"'
        ;;
esac

echo ""
echo "mosaic-term (experimental macOS) installation complete."
echo "Launch with 'mosaic-term', 'mosaic', or by opening:"
echo "  $LAUNCHER"
