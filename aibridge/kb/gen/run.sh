#!/bin/bash
# usage: run.sh gui|cmd script.py [args]; offscreen, sandboxed config, 2 threads
set -e
ROOT=/Users/chilakalanaveenkumar/workarea/ai-cad
BIN=$ROOT/apps/FreeCAD-dev.app/Contents/Resources/bin
T=${KB_TMP:-/tmp/kbfc}; mkdir -p $T/home
export FREECAD_USER_HOME=$T/home OMP_NUM_THREADS=2 PYTHONIOENCODING=ascii:replace
mode=$1; shift
LIM=${KB_TIMEOUT:-900}
if [ "$mode" = gui ]; then
  touch $T/user.cfg $T/system.cfg
  if [ -n "$KB_WINDOWED" ]; then timeout $LIM $BIN/freecad -u $T/user.cfg -s $T/system.cfg "$@"
  else QT_QPA_PLATFORM=offscreen timeout $LIM $BIN/freecad -u $T/user.cfg -s $T/system.cfg "$@"; fi
else
  timeout $LIM $BIN/freecadcmd "$@"
fi
