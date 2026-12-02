#!/bin/bash
# vrun.sh snips.jsonl res.jsonl : resumable headless verification
cd /Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb
export KB_SNIPS=$1 KB_RES=$2
rm -f $2
for i in 1 2 3 4 5 6 7 8; do
  KB_TIMEOUT=600 gen/run.sh cmd $PWD/gen/verify.py > /tmp/kbfc/v.log 2>&1
  grep -aq VDONE /tmp/kbfc/v.log && break
done
