#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════
#  coolkit one-line installer (macOS / Linux)
#
#    curl -fsSL https://raw.githubusercontent.com/vineetkukreti/coolkit/main/install.sh | bash
#
#  Re-run any time to update. Environment overrides:
#    COOLKIT_DIR      install location           (default: ~/coolkit)
#    COOLKIT_BRANCH   git branch                  (default: main)
#    BACKEND_PORT     port the app listens on     (default: 8100)
#    COOLKIT_NO_OPEN  1 = don't open a browser
#    COOLKIT_NO_START 1 = install only, don't start the app
# ══════════════════════════════════════════════════════════════
# Everything lives inside main(), called on the last line, so a partially
# downloaded script never executes anything.

set -euo pipefail

REPO_URL="https://github.com/vineetkukreti/coolkit.git"
PY_VERSION="3.12"
TOTAL_STEPS=7
CURRENT_STEP="starting"
CURRENT_HINT=""

if [ -t 1 ]; then
    G=$'\033[0;32m' C=$'\033[0;36m' Y=$'\033[1;33m' R=$'\033[0;31m'
    B=$'\033[1m' D=$'\033[2m' P=$'\033[38;5;141m' NC=$'\033[0m'
else
    G="" C="" Y="" R="" B="" D="" P="" NC=""
fi

step() { CURRENT_STEP="[$1/$TOTAL_STEPS] $2"; CURRENT_HINT="${3:-}"; printf '\n%s%s%s\n' "$P$B" "$CURRENT_STEP" "$NC"; }
info() { printf '  %s\n' "$*"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$NC" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$NC" "$*"; }
die()  { printf '  %s✗ %s%s\n' "$R" "$*" "$NC" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

on_error() {
    local code=$?
    printf '\n%s✗ Install failed during: %s (exit %s)%s\n' "$R$B" "$CURRENT_STEP" "$code" "$NC" >&2
    [ -z "$CURRENT_HINT" ] || printf '  %sHint:%s %s\n' "$Y" "$NC" "$CURRENT_HINT" >&2
    printf '  Fix the problem above and re-run the same command; the installer is safe to re-run.\n' >&2
    exit "$code"
}

# sudo only when needed, never prompting when there is no TTY.
run_sudo() {
    # shellcheck disable=SC2024  # </dev/tty feeds sudo's password prompt
    if [ "$(id -u)" -eq 0 ]; then "$@"
    elif have sudo && sudo -n true 2>/dev/null; then sudo "$@"
    elif have sudo && [ -r /dev/tty ]; then sudo "$@" </dev/tty
    else return 1
    fi
}

version_ge() { # version_ge 3.12.1 3.11  -> true
    [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" = "$2" ]
}

ensure_git() {
    if have git; then ok "git $(git --version | awk '{print $3}')"; return; fi
    if [ "$(uname -s)" = "Darwin" ]; then
        xcode-select --install >/dev/null 2>&1 || true
        die "git is missing. A macOS dialog to install the Command Line Tools should have opened (or run: xcode-select --install). Re-run this installer when it finishes."
    fi
    local cmd=""
    if have apt-get; then cmd="apt-get update -y && apt-get install -y git"
    elif have dnf; then cmd="dnf install -y git"
    elif have pacman; then cmd="pacman -Sy --noconfirm git"
    elif have zypper; then cmd="zypper --non-interactive install git"
    else die "git is missing and no known package manager was found. Install git and re-run."; fi
    warn "git is missing; installing it with sudo: $cmd"
    run_sudo sh -c "$cmd" || die "Could not install git (sudo unavailable?). Run: sudo $cmd"
    ok "git installed"
}

ensure_uv() {
    if have uv; then ok "uv $(uv --version | awk '{print $2}')"; return; fi
    info "Installing uv (Python manager, no sudo needed)..."
    curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >/dev/null
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    have uv || die "uv installed but not found on PATH"
    ok "uv $(uv --version | awk '{print $2}')"
}

ensure_node() {
    if have node; then
        local v; v="$(node -v | sed 's/^v//')"
        if version_ge "$v" "20"; then ok "node $v"; return; fi
        warn "node $v is older than 20; installing a newer one via fnm"
    fi
    if ! have fnm; then
        if [ -x "$HOME/.local/share/fnm/fnm" ]; then export PATH="$HOME/.local/share/fnm:$PATH"
        else
            info "Installing fnm (Node version manager, no sudo needed)..."
            curl -fsSL https://fnm.vercel.app/install | bash -s -- --skip-shell >/dev/null
            export PATH="$HOME/.local/share/fnm:$HOME/.fnm:$PATH"
        fi
    fi
    have fnm || die "fnm installation failed"
    eval "$(fnm env --shell bash)"
    fnm install --lts >/dev/null
    fnm use lts-latest >/dev/null 2>&1 || fnm use --install-if-missing lts-latest >/dev/null
    have node || die "node still not available after fnm install"
    ok "node $(node -v) (via fnm)"
}

detect_ai() {
    AI_FOUND=()
    local t
    for t in claude codex agy ollama; do
        if have "$t"; then AI_FOUND+=("$t"); ok "$t found"; else info "${D}$t not found${NC}"; fi
    done
    if [ "${#AI_FOUND[@]}" -eq 0 ]; then
        warn "No AI engine detected. Easiest option, Claude Code:"
        info "  npm install -g @anthropic-ai/claude-code   then run 'claude' once to log in"
        info "  (or add a Gemini/NVIDIA API key later in the app's Settings)"
    fi
}

wait_health() { # wait_health port seconds
    local i
    for ((i = 0; i < $2; i++)); do
        curl -sf "http://localhost:$1/api/health" >/dev/null 2>&1 && return 0
        sleep 1
    done
    return 1
}

open_url() {
    [ "${COOLKIT_NO_OPEN:-0}" = "1" ] && return 0
    if have open && [ "$(uname -s)" = "Darwin" ]; then open "$1"
    elif have xdg-open; then xdg-open "$1" >/dev/null 2>&1 &
    else info "Open $1 in your browser"; fi
}

write_launcher() {
    local bin="$HOME/.local/bin"
    mkdir -p "$bin"
    cat > "$bin/coolkit" <<EOF
#!/usr/bin/env bash
# coolkit launcher (generated by install.sh). Usage: coolkit [path-to-open]
set -u
cd "$INSTALL_DIR" || { echo "coolkit not found at $INSTALL_DIR"; exit 1; }
PORT="\${BACKEND_PORT:-$PORT}"
URL="http://localhost:\$PORT\${1:-/}"
if curl -sf "http://localhost:\$PORT/api/health" >/dev/null 2>&1; then
    echo "coolkit is already running at http://localhost:\$PORT"
else
    mkdir -p data/logs
    # FRONTEND_PORT=PORT: run.sh frees FRONTEND_PORT on start; never touch 5173 in prod mode.
    BACKEND_PORT="\$PORT" FRONTEND_PORT="\$PORT" nohup ./run.sh --prod >> data/logs/launcher.log 2>&1 < /dev/null &
    echo "Starting coolkit on port \$PORT ..."
    for _ in \$(seq 1 60); do
        curl -sf "http://localhost:\$PORT/api/health" >/dev/null 2>&1 && break
        sleep 1
    done
    curl -sf "http://localhost:\$PORT/api/health" >/dev/null 2>&1 \\
        || { echo "coolkit did not start; see $INSTALL_DIR/data/logs/backend.log"; exit 1; }
fi
echo "coolkit is running: \$URL"
if [ "\${COOLKIT_NO_OPEN:-0}" != "1" ]; then
    if [ "\$(uname -s)" = "Darwin" ]; then open "\$URL"
    elif command -v xdg-open >/dev/null 2>&1; then xdg-open "\$URL" >/dev/null 2>&1 &
    fi
fi
EOF
    chmod +x "$bin/coolkit"
    ok "Launcher: $bin/coolkit"
    case ":$PATH:" in
        *":$bin:"*) ;;
        *) warn "$bin is not on your PATH. Add this to your ~/.bashrc or ~/.zshrc:"
           info "  export PATH=\"\$HOME/.local/bin:\$PATH\"" ;;
    esac

    if [ "$(uname -s)" = "Linux" ]; then
        local apps="$HOME/.local/share/applications"
        mkdir -p "$apps"
        cat > "$apps/coolkit.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=coolkit
Comment=Job hunting on autopilot
Exec=$bin/coolkit
Terminal=false
Categories=Office;Utility;
EOF
        ok "Desktop entry: $apps/coolkit.desktop"
    fi
}

main() {
    trap on_error ERR
    printf '\n%s  coolkit installer%s\n' "$P$B" "$NC"
    printf '  %s━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%s\n' "$P" "$NC"

    local branch="${COOLKIT_BRANCH:-main}"
    PORT="${BACKEND_PORT:-8100}"
    if [ -f ./run.sh ] && [ -f ./backend/server.py ]; then
        INSTALL_DIR="$(pwd)"
    else
        INSTALL_DIR="${COOLKIT_DIR:-$HOME/coolkit}"
    fi

    # ── 1 ────────────────────────────────────────
    step 1 "Checking prerequisites" "Install the missing tool shown above, then re-run."
    have curl || die "curl is required"
    ensure_git
    ensure_uv
    ensure_node

    # ── 2 ────────────────────────────────────────
    step 2 "Getting the code ($INSTALL_DIR)" "Check your network. If you edited files in $INSTALL_DIR, 'git pull --ff-only' may refuse; commit or stash them."
    if [ -d "$INSTALL_DIR/.git" ]; then
        info "Existing install found, updating..."
        git -C "$INSTALL_DIR" pull --ff-only
        ok "Updated to $(git -C "$INSTALL_DIR" rev-parse --short HEAD)"
    elif [ -e "$INSTALL_DIR" ] && [ -n "$(ls -A "$INSTALL_DIR" 2>/dev/null)" ]; then
        die "$INSTALL_DIR exists and is not a coolkit checkout. Set COOLKIT_DIR to another folder."
    else
        git clone --depth 1 --branch "$branch" "$REPO_URL" "$INSTALL_DIR"
        ok "Cloned into $INSTALL_DIR"
    fi
    cd "$INSTALL_DIR"

    # ── 3 ────────────────────────────────────────
    step 3 "Setting up Python $PY_VERSION environment" "Try: rm -rf $INSTALL_DIR/venv and re-run."
    local vpy="$INSTALL_DIR/venv/bin/python"
    if [ -x "$vpy" ] && "$vpy" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
        ok "Reusing venv ($("$vpy" -V))"
    else
        if [ -d venv ]; then warn "Existing venv is unusable or too old; recreating"; rm -rf venv; fi
        uv python install "$PY_VERSION"
        uv venv --python "$PY_VERSION" venv
        ok "Created venv ($("$vpy" -V))"
    fi
    uv pip install --python "$vpy" -r requirements.txt
    ok "Python packages installed"

    # ── 4 ────────────────────────────────────────
    step 4 "Installing Playwright browser (Chromium)" "Run: $INSTALL_DIR/venv/bin/playwright install --with-deps chromium"
    if [ "$(uname -s)" = "Linux" ] && { [ "$(id -u)" -eq 0 ] || sudo -n true 2>/dev/null; }; then
        if [ "$(id -u)" -eq 0 ]; then venv/bin/playwright install --with-deps chromium
        else sudo -n env "PATH=$PATH" "$INSTALL_DIR/venv/bin/playwright" install --with-deps chromium \
             || venv/bin/playwright install chromium; fi
    else
        venv/bin/playwright install chromium
        if [ "$(uname -s)" = "Linux" ]; then warn "If browser scraping fails with missing libraries, run: sudo $INSTALL_DIR/venv/bin/playwright install-deps chromium"; fi
    fi
    ok "Chromium ready"

    # ── 5 ────────────────────────────────────────
    step 5 "Building the web app" "Try: cd $INSTALL_DIR/frontend-src && rm -rf node_modules && npm ci && npm run build"
    (cd frontend-src && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)
    [ -f frontend/index.html ] || die "Build finished but frontend/index.html is missing"
    ok "Frontend built into frontend/"

    # ── 6 ────────────────────────────────────────
    step 6 "Configuring" "Check permissions on $INSTALL_DIR/config"
    mkdir -p data/logs
    if [ ! -f config/.env ]; then
        cp config/env.example config/.env
        ok "Created config/.env from template"
    else
        ok "Keeping existing config/.env"
    fi
    chmod 600 config/.env 2>/dev/null || true
    if ! grep -qE '^JWT_SECRET=.+' config/.env; then
        local secret
        secret="$("$vpy" -c 'import secrets; print(secrets.token_hex(32))')"
        printf '\n# Generated by install.sh -- signs login sessions. Keep private.\nJWT_SECRET=%s\n' "$secret" >> config/.env
        ok "Generated a private JWT_SECRET (not shown)"
    else
        ok "JWT_SECRET already set"
    fi
    # The backend loads .env from the project root; point it at config/.env.
    [ -e .env ] || [ -L .env ] || { ln -s config/.env .env; ok "Linked .env -> config/.env"; }
    write_launcher

    # ── 7 ────────────────────────────────────────
    step 7 "Detecting AI engines" ""
    detect_ai

    trap - ERR
    local url="http://localhost:$PORT/register"
    if [ "${COOLKIT_NO_START:-0}" != "1" ]; then
        printf '\n%sStarting coolkit...%s\n' "$B" "$NC"
        if COOLKIT_NO_OPEN=1 BACKEND_PORT="$PORT" "$HOME/.local/bin/coolkit" >/dev/null 2>&1 && wait_health "$PORT" 60; then
            ok "coolkit is running at http://localhost:$PORT"
            open_url "$url"
        else
            warn "coolkit did not answer on port $PORT within 60s. Check: tail -f $INSTALL_DIR/data/logs/backend.log"
        fi
    fi

    local ai="none"
    if [ "${#AI_FOUND[@]}" -gt 0 ]; then ai="${AI_FOUND[*]}"; fi
    printf '\n%s══════════════════════════════════════════════════%s\n' "$C" "$NC"
    printf '  %sInstalled:%s   %s\n' "$B" "$NC" "$INSTALL_DIR"
    printf '  %sOpen:%s        %s\n' "$B" "$NC" "$url"
    printf '  %sStart again:%s coolkit   (or %s/run.sh --prod)\n' "$B" "$NC" "$INSTALL_DIR"
    printf '  %sUpdate:%s      re-run the install command\n' "$B" "$NC"
    printf '  %sAI engines:%s  %s\n' "$B" "$NC" "$ai"
    printf '%s──────────────────────────────────────────────────%s\n' "$C" "$NC"
    printf '  %sNext:%s Create your account, then the setup wizard will\n' "$G$B" "$NC"
    printf '        connect your AI, read your resume and log you in to LinkedIn and Naukri.\n'
    printf '%s══════════════════════════════════════════════════%s\n\n' "$C" "$NC"
}

main "$@"
