#!/bin/bash
# doctor.sh — READ-ONLY readiness check for building Interview Coach on macOS.
# Installs nothing, changes no settings, writes no files.
# Run it as a file (do not paste its contents):
#   bash scripts/doctor.sh 2>&1 | pbcopy
# then paste the clipboard into the chat.

ok()   { echo "PASS  $*"; }
warn() { echo "WARN  $*"; }
bad()  { echo "FAIL  $*"; }
sec()  { echo; echo "== $1 =="; }

# Load per-user toolchains the same way a new Terminal window would (read-only).
[ -s "$HOME/.nvm/nvm.sh" ] && . "$HOME/.nvm/nvm.sh" >/dev/null 2>&1
[ -s "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"

sec "System"
echo "macOS $(sw_vers -productVersion) ($(sw_vers -buildVersion)), $(uname -m), $(sysctl -n hw.model)"
pmset -g batt | head -n 1 | sed 's/^/power: /'
df -h / | tail -n 1 | awk '{print "disk free: " $4}'
echo "gatekeeper: $(spctl --status 2>&1)"

sec "Memory"
memory_pressure 2>/dev/null | tail -n 1
echo "top memory users (MB):"
ps -Ao rss=,comm= | sort -rn | head -n 6 | awk '{printf "  %6.0f  %s\n", $1/1024, $2}'

sec "Shell startup files"
for f in ~/.bash_profile ~/.bashrc ~/.profile ~/.zshrc; do
  [ -f "$f" ] && echo "$f: nvm=$(grep -c NVM_DIR "$f") cargo=$(grep -c cargo/env "$f") conda=$(grep -c 'conda initialize' "$f")"
done

sec "Compiler / SDK"
xcode-select -p >/dev/null 2>&1 && ok "CLT at $(xcode-select -p)" || bad "Command Line Tools missing"
echo "macOS SDK: $(xcrun --show-sdk-version 2>&1)"
clang --version 2>&1 | head -n 1

sec "Node"
echo "node on PATH: $(command -v node || echo none)"
echo "all node copies: $(which -a node 2>/dev/null | tr '\n' ' ')"
if command -v node >/dev/null; then
  nv=$(node -v); arch=$(node -p process.arch)
  case "$nv" in v22.*) ok "node $nv ($arch)";; *) warn "node $nv — expected v22.x";; esac
  echo "npm $(npm -v)"
  command -v nvm >/dev/null 2>&1 && echo "nvm $(nvm --version), default -> $(nvm alias default 2>/dev/null | head -n 1)"
else bad "node not found"; fi
command -v claude >/dev/null && echo "claude code: $(claude --version 2>/dev/null | tr -d '\n')"

sec "Rust"
if command -v cargo >/dev/null; then
  ok "$(rustc --version)"; echo "$(cargo --version)"
  echo "active: $(rustup show active-toolchain 2>/dev/null)"
  echo "targets: $(rustup target list --installed 2>/dev/null | tr '\n' ' ')"
else bad "cargo not found"; fi

sec "Python"
py=$(command -v python3); echo "python3: $py"
python3 -c "import sys,platform,ssl,sqlite3;print('version',platform.python_version(),'| arch',platform.machine());print(ssl.OPENSSL_VERSION);print('sqlite',sqlite3.sqlite_version)"
python3 -c "import sqlite3;c=sqlite3.connect(':memory:');c.execute('create virtual table t using fts5(x)');print('FTS5: available')" 2>&1 | sed 's/^/  /'
python3 -c "import venv" 2>/dev/null && ok "venv module available" || bad "venv module missing"
if command -v conda >/dev/null; then
  echo "conda: $(conda --version 2>&1) | $(conda config --show auto_activate_base 2>/dev/null)"
  if [ -n "$CONDA_DEFAULT_ENV" ]; then warn "a conda env is active in this shell: $CONDA_DEFAULT_ENV" ; else ok "no conda env active"; fi
fi

sec "Git / GitHub"
echo "git user.name:  $(git config --global user.name || echo '(not set)')"
echo "git user.email: $(git config --global user.email || echo '(not set)')"
gh auth status 2>&1 | grep -E "Logged in|Token scopes" | sed 's/^ *//'

sec "Audio"
ls /Library/Audio/Plug-Ins/HAL 2>/dev/null | sed 's/^/HAL plug-in: /'
ls /Library/Audio/Plug-Ins/HAL 2>/dev/null | grep -qi blackhole && ok "BlackHole installed" || warn "BlackHole not installed (needed at milestone 2)"

sec "PATH order"
echo "$PATH" | tr ':' '\n' | head -n 12

echo; echo "== done (nothing was changed) =="
