#!/bin/bash
# store.sh <slug>... : store pending analyses, then print the next batch and advance the pointer
cd ~/workarea/ai-cad/kg
for s in "$@"; do .venv/bin/python tools/add_analysis.py data/pending/$s.analysis.json && mv data/pending/$s.analysis.json data/pending/done/; done
[ "$INDEX" = 1 ] && ./cadkg index | tail -1
python3 -c "
import json;b=json.load(open('waves/wave1_rest.json'));i=int(open('waves/next_batch.txt').read())
print('NEXT',i,json.dumps(b[i]) if i<len(b) else 'none'); open('waves/next_batch.txt','w').write(str(i+1))"
