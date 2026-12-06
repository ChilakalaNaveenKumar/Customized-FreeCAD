#!/bin/bash
# Runs the tests one at a time under the shared FreeCAD lock; prints a pass/fail/skip table; exit 1 if any file failed.
# usage: tests/run_all.sh [tests/test_a.py tests/test_b.py ...]   (no arguments: every tests/test_*.py)
# With no arguments the end-to-end run (tests/e2e/run_e2e.sh, needs a logged-in session) goes last; E2E=0 skips it.
# env: FREECADCMD (binary), TEST_TIMEOUT (seconds per file, default 3600), RUN_ALL_OUT (folder for the outputs)
cd "$(dirname "$0")/.." || exit 2
FC="${FREECADCMD:-$PWD/../apps/FreeCAD-dev.app/Contents/Resources/bin/freecadcmd}"
LIMIT="${TEST_TIMEOUT:-3600}"
OUT="${RUN_ALL_OUT:-$(mktemp -d "${TMPDIR:-/tmp}/aibridge_tests.XXXXXX")}"
mkdir -p "$OUT" || exit 2
[ -x "$FC" ] || { echo "freecadcmd not found at $FC (set FREECADCMD)"; exit 2; }
e2e=0; [ $# -gt 0 ] || { set -- tests/test_*.py; e2e="${E2E:-1}"; }

pass=0; fail=0; skip=0; rows=()
for f in "$@"; do
    name="$(basename "$f" .py)"
    log="$OUT/$name.txt"
    if [ ! -f "$f" ]; then
        code=127; state=FAIL; last="no such file"
    else
        start=$SECONDS
        # perl's alarm ends a hung test: the exec'd freecadcmd inherits it and gets SIGALRM (exit 142)
        FC="$FC" F="$f" LOG="$log" LIMIT="$LIMIT" /usr/bin/lockf -t 900 .fc_test.lock sh -c \
            'cp .testcfg/user.cfg.seed .testcfg/user.cfg && OMP_NUM_THREADS=2 perl -e "alarm shift; exec @ARGV" "$LIMIT" "$FC" -u .testcfg/user.cfg "$F" > "$LOG" 2>&1'
        code=$?
        last="$(grep -E '^(ALL OK|ALL PASS|SKIP:|FAILS|FAILED)' "$log" 2>/dev/null | tail -1 | cut -c1-90)"
        [ -n "$last" ] || last="$(grep -v '^[[:space:]]*$' "$log" 2>/dev/null | tail -1 | cut -c1-90)"
        if [ $code -eq 142 ]; then state=FAIL; last="timed out after ${LIMIT}s"
        elif [ $code -eq 75 ]; then state=FAIL; last="another FreeCAD test held the lock for 900 s"
        elif [ $code -ne 0 ]; then state=FAIL
        elif grep -q '^SKIP' "$log"; then state=SKIP
        else state=PASS; fi
        last="$last ($((SECONDS - start))s)"
    fi
    case $state in PASS) pass=$((pass + 1));; SKIP) skip=$((skip + 1));; *) fail=$((fail + 1));; esac
    row="$(printf '%-4s  %4s  %-36s  %s' "$state" "$code" "$name" "$last")"
    echo "$row"
    rows+=("$row")
done

total=$#
if [ "$e2e" = 1 ]; then
    start=$SECONDS; total=$((total + 1))
    sh tests/e2e/run_e2e.sh > "$OUT/e2e.txt" 2>&1; code=$?
    if [ $code -eq 0 ]; then state=PASS; pass=$((pass + 1)); else state=FAIL; fail=$((fail + 1)); fi
    row="$(printf '%-4s  %4s  %-36s  %s' "$state" "$code" "e2e (window + worker)" "$(grep -cE 'PASS' "$OUT/e2e.txt") scenario lines PASS ($((SECONDS - start))s)")"
    echo "$row"; rows+=("$row")
fi

echo
echo "state  exit  file                                  last line"
printf '%s\n' "${rows[@]}"
echo
echo "$pass passed, $fail failed, $skip with skipped checks, of $total files; outputs in $OUT"
[ $fail -eq 0 ]
