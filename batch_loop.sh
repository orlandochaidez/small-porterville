#!/bin/bash
# Whole-city raw batch, self-relaunching loop.
# Workers=1: renders are CPU-bound (a single render saturates ~1.4 of the
# VM's 1.5 shared CPUs in SwiftShader), so parallelism adds no throughput:
# workers=2 measured ~212s/tile, sequential ~185-210s/tile, workers=3 mostly
# times out (1/6 passed). Sequential also burns fewer root requests
# (fewer TILES_NEVER_SETTLED retries). Settle 300s: first-try passes.
cd ~/workspace/small-porterville
while true; do
  python3 city_batch.py --workers 1 --settle-timeout 300 >> city-batch.log 2>&1
  echo "--- batch pass exited $? at $(date -u +%H:%M:%S) ---" >> city-batch.log
  DONE=$(python3 -c "
import json
m=json.load(open('city-manifest.json'))
print(sum(1 for t in m['tiles'] if t.get('status')=='done'))
")
  TOTAL=$(python3 -c "import json; print(len(json.load(open('city-manifest.json'))['tiles']))")
  echo "progress: $DONE / $TOTAL done" >> city-batch.log
  if [ "$DONE" -ge "$TOTAL" ]; then echo "ALL DONE $DONE/$TOTAL"; break; fi
  sleep 10
done
