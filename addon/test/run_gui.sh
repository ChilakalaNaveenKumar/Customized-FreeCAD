#!/bin/bash
# Launch the dev app with an isolated user home/config, run a test script, kill only the PID we started.
R=/Users/chilakalanaveenkumar/workarea/ai-cad
SCRIPT=${1:-$R/addon/test/gui_test.py}
rm -rf $R/addon/test/home; mkdir -p $R/addon/test/home
rm -f $R/addon/test/cfg/user.cfg $R/addon/test/cfg/system.cfg
export FREECAD_USER_HOME=$R/addon/test/home
$R/apps/FreeCAD-dev.app/Contents/MacOS/FreeCAD -u $R/addon/test/cfg/user.cfg -s $R/addon/test/cfg/system.cfg $SCRIPT >$R/addon/test/gui.log 2>&1 &
P=$!
echo "launched PID $P"
for i in $(seq 1 ${2:-80}); do sleep 1; kill -0 $P 2>/dev/null || { echo "exited after ${i}s"; exit 0; }; done
echo "timeout, killing PID $P"; kill $P
