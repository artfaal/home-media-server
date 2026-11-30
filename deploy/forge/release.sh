#!/bin/bash
set -euo pipefail

if [ "$#" -gt 1 ]; then
    printf 'Usage: %s [<rev>]\n' "$0" >&2
    exit 2
fi

repo=$(cd "$(dirname "$0")/../.." && pwd)
revision=$(git -C "$repo" rev-parse --verify --end-of-options "${1:-HEAD}^{commit}")

remote_script=$(cat <<'REMOTE'
set -eu
umask 077

revision=$1
app="$HOME/PROJECTS/home-media-server"
state="$HOME/.config/torrent-manager"
domain=gui/501
job="$domain/local.torrent-manager"
plist="$HOME/Library/LaunchAgents/local.torrent-manager.plist"
requirements=torrent-manager-requirements.txt
lock="$state/release.lock"
stage=
phase=prepare

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

job_info() {
    launchctl print "$job" 2>/dev/null
}

stop_agent() {
    old_pid=$(job_info | awk '$1 == "pid" && $2 == "=" { print $3; exit }')
    if job_info >/dev/null; then
        launchctl bootout "$job" || return
    fi
    for _ in $(seq 35); do
        if ! job_info >/dev/null &&
            { [ -z "$old_pid" ] || ! kill -0 "$old_pid" 2>/dev/null; }; then
            return 0
        fi
        sleep 1
    done
    return 1
}

running_pid() {
    job_info | awk '
        $1 == "state" && $2 == "=" && $3 == "running" { running = 1 }
        $1 == "pid" && $2 == "=" { pid = $3 }
        END { if (running) print pid }
    '
}

start_agent() {
    launchctl bootstrap "$domain" "$plist" || return
    previous_pid=
    for _ in $(seq 25); do
        pid=$(running_pid)
        if [ -n "$pid" ] && [ "$pid" = "$previous_pid" ]; then
            return 0
        fi
        previous_pid=$pid
        sleep 1
    done
    return 1
}

rollback() {
    stop_agent || return
    if [ -d "$backup/torrent_manager" ]; then
        if [ -d "$app/torrent_manager" ]; then
            mv "$app/torrent_manager" "$stage/failed" || return
        fi
        cp -pR "$backup/torrent_manager" "$app/" || return
    fi
    cp -p "$backup/REVISION" "$app/REVISION" || return
    start_agent
}

cleanup() {
    result=$?
    trap - EXIT
    trap '' HUP INT TERM
    if [ "$phase" = deploy ]; then
        if rollback; then
            printf 'Previous release restored.\n' >&2
        else
            phase=preserve
            printf 'Automatic rollback failed. Inspect %s\n' "$stage" >&2
        fi
    fi
    if [ -n "$stage" ]; then
        if [ "$phase" = preserve ]; then
            trash "$stage/new" || printf 'Could not trash %s/new\n' "$stage" >&2
        else
            trash "$stage" || printf 'Could not trash %s\n' "$stage" >&2
        fi
    fi
    trash "$lock" || printf 'Could not trash %s\n' "$lock" >&2
    exit "$result"
}

if [ "$(id -u)" != 501 ] || ! launchctl print "$domain" >/dev/null; then
    fail "Forge needs an active graphical session for UID 501."
fi
if [ ! -x "$app/.venv/bin/python" ] || [ ! -f "$plist" ] ||
    [ ! -d "$app/torrent_manager" ] || [ ! -f "$app/REVISION" ]; then
    fail "Forge needs an existing Torrent Manager installation."
fi
mkdir "$lock" || fail "Could not acquire $lock."
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

stage=$(mktemp -d "$state/release.XXXXXX")
backup="$stage/backup"
mkdir "$stage/new" "$backup"
tar -xf - -C "$stage/new"
[ -f "$stage/new/torrent_manager/__main__.py" ] || fail "Archive is missing the bot entry point."
cmp -s "$stage/new/$requirements" "$app/$requirements" ||
    fail "Requirements differ. Prepare and verify the new Python environment before releasing."
(cd "$stage/new" && "$app/.venv/bin/python" -B -m torrent_manager --help >/dev/null) ||
    fail "The bot failed to load in the existing Python environment."
printf '%s\n' "$revision" > "$stage/new/REVISION"
cp -p "$app/REVISION" "$backup/"

phase=deploy
stop_agent || fail "Torrent Manager did not stop."
mv "$app/torrent_manager" "$backup/"
mv "$stage/new/torrent_manager" "$app/"
mv "$stage/new/REVISION" "$app/REVISION"
start_agent || fail "Torrent Manager did not start."
phase=preserve
printf 'Running release %s\nBackup: %s\n' "$revision" "$backup"
REMOTE
)

# SSH passes the command through the remote login shell before /bin/sh reads it.
quoted_script=$(printf '%s' "$remote_script" | sed "s/'/'\\\\''/g")
git -C "$repo" archive --format=tar "$revision" torrent_manager torrent-manager-requirements.txt |
    ssh -T forge "/bin/sh -c '$quoted_script' release $revision"
