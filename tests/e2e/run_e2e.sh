#!/bin/bash
# End-to-end test of the AI path: fcad -> socket -> the AI's worker FreeCAD -> step file -> the window.
# Starts its OWN FreeCAD window (own config, own user-data, own port and folders), drives it only through
# client/fcad, prints a PASS/FAIL table, exits 1 on any failure and stops only the processes it started.
# usage: tests/e2e/run_e2e.sh            (holds .fc_test.lock for the whole run; waits up to 1800 s for it)
# env:   E2E_LAUNCH=hidden|background|front (default hidden: never on screen)   E2E_TIMEOUT=seconds per scenario (180)
#        E2E_ONLY=a,b,...   E2E_CLAUDE=1 (one real chat turn, costs money)   E2E_OUT=folder for the run's files
#        E2E_TOTAL=seconds for the whole run (840)   E2E_APP=path of FreeCAD-dev.app
HERE="$(cd "$(dirname "$0")" && pwd -P)"
AIB="$(cd "$HERE/../.." && pwd -P)"
if [ -z "$E2E_LOCKED" ]; then
    E2E_LOCKED=1 exec /usr/bin/lockf -t 1800 "$AIB/.fc_test.lock" "$0" "$@"
fi
APP="${E2E_APP:-$AIB/../apps/FreeCAD-dev.app}"
BIN="$APP/Contents/MacOS/FreeCAD"
[ -x "$BIN" ] || { echo "FreeCAD not found at $BIN (set E2E_APP)"; exit 2; }
mkdir -p "${E2E_OUT:-${TMPDIR:-/tmp}}" || exit 2
RUN="$(mktemp -d "${E2E_OUT:-${TMPDIR:-/tmp}}/aibridge_e2e.XXXXXX")" || exit 2
RUN="$(cd "$RUN" && pwd -P)"
mkdir -p "$RUN/cfg" "$RUN/home" "$RUN/pipe" "$RUN/replays" "$RUN/autosave" "$RUN/out"
cp "$AIB/.testcfg/user.cfg.seed" "$RUN/cfg/user.cfg" || exit 2
cp "$AIB/.testcfg/user.cfg.seed" "$RUN/cfg/reopen.cfg" || exit 2
: > "$RUN/pids"
MODE="${E2E_LAUNCH:-hidden}"
# a free port from the system's own range: never 47800-47809, where the person's FreeCAD listens
PORT="$(/usr/bin/python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"

stop_ours() {
    # only PIDs this run recorded, and only while the PID still is that process: the FreeCADs name this run's
    # folder on their command line, the chat turn's claude its stream-json output
    for sig in TERM KILL; do
        hit=0
        while read -r pid role; do
            [ -n "$pid" ] || continue
            mark="$RUN/"
            [ "$role" = claude ] && mark="--output-format stream-json"
            if ps -p "$pid" -o command= 2>/dev/null | grep -qF -- "$mark"; then
                kill -"$sig" "$pid" 2>/dev/null && hit=1
            fi
        done < "$RUN/pids"
        [ $hit -eq 1 ] && [ "$sig" = TERM ] && sleep 3
    done
}
trap 'stop_ours' EXIT
trap 'exit 130' INT TERM

VARS=(FREECAD_USER_HOME="$RUN/home" AIBRIDGE_WINDOW_PORT="$PORT" AIBRIDGE_PIPE_DIR="$RUN/pipe"
      AIBRIDGE_REPLAY_DIR="$RUN/replays" AIBRIDGE_AUTOSAVE_DIR="$RUN/autosave" OMP_NUM_THREADS=2)
ARGS=(-u "$RUN/cfg/user.cfg" -s "$RUN/cfg/system.cfg" "$HERE/e2e_window_boot.py")
case "$MODE" in
    hidden|background)
        OPEN=(/usr/bin/open -n -g)
        [ "$MODE" = hidden ] && OPEN+=(-j)
        for v in "${VARS[@]}"; do OPEN+=(--env "$v"); done
        "${OPEN[@]}" --stdout "$RUN/window.out" --stderr "$RUN/window.out" -a "$APP" --args "${ARGS[@]}" || exit 2
        WPID=""
        for _ in $(seq 1 100); do
            WPID="$(ps -axo pid=,command= | grep -F -- "-u $RUN/cfg/user.cfg" | grep -v grep | awk 'NR==1{print $1}')"
            [ -n "$WPID" ] && break
            sleep 0.2
        done
        ;;
    front)
        env "${VARS[@]}" "$BIN" "${ARGS[@]}" > "$RUN/window.out" 2>&1 &
        WPID=$!
        ;;
    *) echo "E2E_LAUNCH must be hidden, background or front"; exit 2;;
esac
[ -n "$WPID" ] || { echo "the test's FreeCAD did not start (see $RUN/window.out)"; exit 1; }
echo "$WPID window" >> "$RUN/pids"
echo "e2e: FreeCAD window pid $WPID, port $PORT, launch=$MODE, files in $RUN"

E2E_RUN="$RUN" E2E_PORT="$PORT" E2E_WINDOW_PID="$WPID" E2E_AIB="$AIB" E2E_APP="$APP" E2E_LAUNCH="$MODE" \
    perl -e 'alarm shift; exec @ARGV' "${E2E_TOTAL:-840}" /usr/bin/python3 -I "$HERE/e2e_driver.py"
code=$?
[ $code -eq 142 ] && echo "FAIL  the whole run passed its ${E2E_TOTAL:-840} s limit and was stopped"
echo "e2e: outputs in $RUN (calls.log, results.json, window.out, pipe/worker.log)"
exit $code
