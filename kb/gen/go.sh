#!/bin/bash
# go.sh <script> : run gui script in bg, pid -> /tmp/kbfc/pid
cd /Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb
rm -f /tmp/kbfc/prog.txt
KB_TIMEOUT=${KB_TIMEOUT:-900} gen/run.sh ${MODE:-gui} "$@" > /tmp/kbfc/cmd.log 2>&1 &
echo $! > /tmp/kbfc/pid
