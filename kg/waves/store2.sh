#!/bin/bash
# store2.sh <slug>... : store pending analyses, print next wave-2 batch
cd ~/workarea/ai-cad/kg
for s in "$@"; do .venv/bin/python tools/add_analysis.py data/pending/$s.analysis.json && mv data/pending/$s.analysis.json data/pending/done/; done
python3 -c "
import json;b=json.load(open('waves/wave2.json'));i=int(open('waves/next2.txt').read())
print('NEXT',i,json.dumps(b[i]) if i<len(b) else 'none'); open('waves/next2.txt','w').write(str(i+1))"
