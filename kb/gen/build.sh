#!/bin/bash
# Full pipeline; each FreeCAD step runs alone (no parallel FreeCAD processes).
set -e
cd /Users/chilakalanaveenkumar/workarea/ai-cad/aibridge/kb
KB_TIMEOUT=900 gen/run.sh gui $PWD/gen/x_commands.py   # may need a retry: hangs on AutoCADFeel/Std_Expressions are skipped in the script
for i in 1 2 3 4 5 6; do rm -f raw/objects.jsonl; gen/run.sh cmd $PWD/gen/x_objects.py | grep -aq DONE && break; done
for i in 1 2 3 4 5; do gen/run.sh cmd $PWD/gen/x_api.py | grep -aq DONE && break; done
python3 gen/fetch_wiki.py            # 1 request/second, cached in cache/
python3 gen/build_cards.py           # writes cards + raw/snips_all.jsonl
gen/vrun.sh $PWD/raw/snips_all.jsonl $PWD/raw/verify_results.jsonl
python3 gen/build_cards.py           # merges verification results
python3 gen/coverage.py
