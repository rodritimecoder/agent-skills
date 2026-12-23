#!/usr/bin/env bash
set -euo pipefail
ROOT="${OMNICLI_MCPFS_ROOT:-$HOME/.local/share/omnicli/mcpfs}"
BIN="${MCPFS_FUSE_BIN:-/home/rodri/src/mcpfs/target/release/mcpfs-fusefs}"
FIXTURE="${MCPFS_FIXTURE_SERVER:-/home/rodri/src/mcpfs/tests/mcp_server.py}"
usage() { printf '%s\n' 'usage: mcpfs-mount.sh up [--trusted] <name> <uri> [-- command args...]' '       mcpfs-mount.sh down <name>' '       mcpfs-mount.sh probe' '' 'Mounted tools are direct Bash scripts run with user permissions and are NOT policy-gated; mount trusted servers only (use isolate-run/subagent-spaces for untrusted servers, pass --trusted or OMNICLI_MCPFS_TRUSTED=1).' >&2; }
die() { echo "mcpfs-mount: $1" >&2; exit "${2:-1}"; }
need_fuse() { [ -r /dev/fuse ] && [ -w /dev/fuse ] || die "/dev/fuse is missing or not readable/writable"; command -v fusermount3 >/dev/null 2>&1 || die "fusermount3 is required"; command -v mountpoint >/dev/null 2>&1 || die "mountpoint is required"; [ -x "$BIN" ] || die "mcpfs-fusefs not found or not executable (set MCPFS_FUSE_BIN)"; }
require_trust() { if [ "${OMNICLI_MCPFS_TRUSTED:-0}" != "1" ] && [ "${TRUSTED_FLAG:-0}" != "1" ]; then die "refusing untrusted direct tool mount: mounted tools are direct Bash scripts run with user permissions and are not policy-gated; use isolate-run/subagent-spaces for untrusted servers, or acknowledge a trusted server with --trusted / OMNICLI_MCPFS_TRUSTED=1" 2; fi; }
dir_for() { [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || die "invalid name: $1" 2; printf '%s/%s' "$ROOT" "$1"; }
is_mounted() { mountpoint -q "$1" 2>/dev/null; }
cmd_up() {
  TRUSTED_FLAG=0
  while [ "${1:-}" = "--trusted" ]; do TRUSTED_FLAG=1; shift; done
  [ "$#" -ge 2 ] || { usage; exit 2; }
  require_trust
  local name="$1" uri="$2"; shift 2
  local dir pidfile logfile pending attempt old
  dir=$(dir_for "$name"); pidfile="$ROOT/.$name.pid"; logfile="$ROOT/.$name.log"
  local -a extra=()
  if [ "${1:-}" = "--" ]; then shift; extra=("$@"); fi
  need_fuse; mkdir -p "$ROOT"
  if is_mounted "$dir"; then die "$name is already mounted at $dir"; fi
  if [ -f "$pidfile" ]; then old=$(cat "$pidfile" 2>/dev/null || true); if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then die "$name already has a live mount process $old"; fi; rm -f "$pidfile"; fi
  mkdir -p "$dir"
  if [ "${#extra[@]}" -gt 0 ]; then nohup "$BIN" mount "$uri" "$dir" -- "${extra[@]}" >"$logfile" 2>&1 & else nohup "$BIN" mount "$uri" "$dir" >"$logfile" 2>&1 & fi
  pending=$!; printf '%s\n' "$pending" >"$pidfile"
  for ((attempt = 0; attempt < 150; attempt += 1)); do
    if is_mounted "$dir"; then echo "$dir"; return 0; fi
    if ! kill -0 "$pending" 2>/dev/null; then wait "$pending" 2>/dev/null || true; cat "$logfile" >&2 || true; rm -f "$pidfile"; rmdir "$dir" 2>/dev/null || true; die "mount failed for $name"; fi
    sleep 0.1
  done
  kill "$pending" 2>/dev/null || true; wait "$pending" 2>/dev/null || true; cat "$logfile" >&2 || true; rm -f "$pidfile"; rmdir "$dir" 2>/dev/null || true; die "mount did not become ready at $dir"
}
cmd_down() {
  [ "$#" -eq 1 ] || { usage; exit 2; }
  local name="$1" dir pidfile logfile pid attempt
  dir=$(dir_for "$name"); pidfile="$ROOT/.$name.pid"; logfile="$ROOT/.$name.log"
  if is_mounted "$dir"; then fusermount3 -uz -- "$dir" || fusermount3 -u -- "$dir" || die "failed to unmount $dir"; fi
  if [ -f "$pidfile" ]; then pid=$(cat "$pidfile" 2>/dev/null || true); if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then kill "$pid" 2>/dev/null || true; for ((attempt = 0; attempt < 50; attempt += 1)); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done; fi; rm -f "$pidfile"; fi
  rmdir "$dir" 2>/dev/null || true; rm -f "$logfile"
}
ACTIVE_NAME=""
cleanup_active() { if [ -n "$ACTIVE_NAME" ]; then cmd_down "$ACTIVE_NAME" >/dev/null 2>&1 || true; ACTIVE_NAME=""; fi; }
cmd_probe() {
  need_fuse; [ -f "$FIXTURE" ] || die "bundled trusted fixture missing: $FIXTURE"
  local name="probe-$$" dir hits out
  dir=$(dir_for "$name"); ACTIVE_NAME="$name"; trap cleanup_active EXIT
  cmd_up --trusted "$name" stdio:// -- python3 "$FIXTURE" >/dev/null
  [ -x "$dir/search" ] || die "mounted search helper missing"
  hits=$("$dir/search" --tools 'return the arguments'); printf '%s\n' "$hits"
  printf '%s' "$hits" | grep -q 'tools/do_stuff' || die "root search did not return tools/do_stuff"
  [ -x "$dir/tools/do_stuff" ] || die "mounted tool do_stuff missing"
  out=$("$dir/tools/do_stuff" --foo 7); printf '%s\n' "$out"
  printf '%s' "$out" | grep -Eq '"foo"[[:space:]]*:[[:space:]]*7' || die "mounted tool call did not return foo 7"
  cmd_down "$name"; ACTIVE_NAME=""; trap - EXIT
  [ ! -e "$dir" ] || die "mount directory was not cleaned up: $dir"
  echo "mcpfs probe ok: mount, root search, tool call, unmount clean"
}
case "${1:-}" in
  up) shift; cmd_up "$@" ;;
  down) shift; cmd_down "$@" ;;
  probe) shift; cmd_probe "$@" ;;
  *) usage; exit 2 ;;
esac
