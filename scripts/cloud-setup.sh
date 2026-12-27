#!/usr/bin/env bash
# Gets a Claude Code cloud session (Ubuntu) ready to build and test AirHail.
# Run by the SessionStart hook in .claude/settings.json; does nothing on your own computer.
# Safe to run again: it installs only what changed.
[ "$CLAUDE_CODE_REMOTE" = "true" ] || exit 0
cd "$(dirname "$0")/.." || exit 0
LOG=/tmp/airhail-setup.log
: > "$LOG"
SUDO=""; [ "$(id -u)" = 0 ] || SUDO="sudo"
failed=""
was_clean=""; [ -z "$(git status --porcelain 2>/dev/null)" ] && was_clean=1
step() { local name=$1; shift; echo "== $name" >>"$LOG"; "$@" >>"$LOG" 2>&1 || failed="$failed $name;"; }

# PostgreSQL where the code expects it: this computer, port 54330 (as docker-compose.yml does).
database() {
  local conf
  conf=$(ls /etc/postgresql/*/main/postgresql.conf | head -1) || return 1
  $SUDO sed -i 's/^#\?port *=.*/port = 54330/' "$conf" || return 1
  $SUDO service postgresql restart || return 1
  local run="psql -p 54330 -v ON_ERROR_STOP=1"
  $SUDO su postgres -c "$run -tAc \"SELECT 1 FROM pg_roles WHERE rolname='airhail'\"" | grep -q 1 \
    || $SUDO su postgres -c "$run -c \"CREATE ROLE airhail LOGIN SUPERUSER PASSWORD 'airhail-local-only'\"" || return 1
  $SUDO su postgres -c "$run -tAc \"SELECT 1 FROM pg_database WHERE datname='airhail'\"" | grep -q 1 \
    || $SUDO su postgres -c "$run -c 'CREATE DATABASE airhail OWNER airhail'"
}

python_packages() {
  [ -x .venv/bin/python ] || python3 -m venv .venv || return 1
  .venv/bin/python -m pip install -q -e ".[server]" pytest httpx playwright
}

# Playwright's own Node needs this library, which small images leave out.
libraries() {
  ldconfig -p | grep -q 'libatomic\.so\.1' && return 0
  $SUDO apt-get install -y -q libatomic1 || { $SUDO apt-get update -q && $SUDO apt-get install -y -q libatomic1; }
}

# npm ci and build, skipped when the sources have not changed since the last time.
node_package() {
  local dir=$1 sum
  sum=$(find "$dir" -type f -not -path '*/node_modules/*' -not -path '*/dist/*' -not -path '*/.next/*' \
        -not -path '*/out/*' -not -name '*.tsbuildinfo' -not -name next-env.d.ts -print0 \
        | sort -z | xargs -0 sha1sum | sha1sum)
  [ -d "$dir/node_modules" ] && [ "$(cat "$dir/node_modules/.airhail-built" 2>/dev/null)" = "$sum" ] && return 0
  (cd "$dir" && npm ci --no-audit --no-fund && npm run build) || return 1
  echo "$sum" > "$dir/node_modules/.airhail-built"
}

# The browser tests ask for "chrome"; the image keeps it somewhere else.
chrome() {
  [ -e /opt/google/chrome/chrome ] && return 0
  local found=${CHROME_PATH:-/usr/bin/google-chrome}
  [ -x "$found" ] && $SUDO mkdir -p /opt/google/chrome && $SUDO ln -s "$found" /opt/google/chrome/chrome
}

step database database
step libraries libraries
step python python_packages
for dir in sdk/web sdk/react sdk/vue sdk/angular examples/react-app \
           examples/frameworks/react examples/frameworks/vue examples/frameworks/angular portal; do
  step "$dir" node_package "$dir"
done
step extension node connectors/extension/build.mjs
step chrome chrome
# The builds are committed; rebuilding on another system shouldn't leave the tree dirty. Only when
# nothing had been changed before, so work in progress is never thrown away.
[ -n "$was_clean" ] && git checkout -q -- ':(glob)sdk/*/dist/**' ':(glob)examples/**/dist/**' connectors/extension/dist 2>>"$LOG"

# What this prints is shown to Claude at the start of the session.
if [ -n "$failed" ]; then echo "AirHail cloud setup had problems in:$failed see $LOG"
else echo "AirHail cloud setup done: PostgreSQL on 54330, .venv ready, packages built."; fi
exit 0
