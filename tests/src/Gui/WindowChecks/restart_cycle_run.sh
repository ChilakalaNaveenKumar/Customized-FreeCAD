#!/bin/bash
# Run one restart-cycle window check: restart_cycle_run.sh <check> <result file> <scratch dir>
# The private home lives in <scratch dir>/home_<check> and is removed at the end.
C="$1"; R="$2"; H="$3/home_$C"; D="$(cd "$(dirname "$0")" && pwd)"
FC="$HOME/workarea/ai-cad/cpp/lane_tools/fcgui.sh"
mkdir -p "$H"
phase() { p="$1"; shift; RESULT="$R" CHECK="$C" PHASE="$p" FCGUI_HOME="$H" "$FC" "$@" "$D/restart_cycle_check.py" >>"$R.log" 2>&1; }
case "$C" in
  dock_width)
    phase a
    perl -pi -e 's|(<FCText Name="Geometry">)[^<]*|${1}100 80 900 600|' "$H/user.cfg"
    phase b ;;
  toolbars)
    phase a; phase b; phase c ;;
  locked) phase a; phase b ;;
  rtl) phase a --reverse; phase b --reverse ;;
  layout) phase a; phase b ;;
  *) echo "unknown check $C"; exit 2 ;;
esac
find "$H" -depth -delete
grep -E "PASS|FAIL|ERROR|WATCHDOG" "$R"
