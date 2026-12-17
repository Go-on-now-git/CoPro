#!/bin/bash
# Nu-B nightly batch: build N beats one at a time, gate each with `copro check`, update the catalogue.
# Rotates styles; seed counter persists. Never deletes: FAILs are logged to rejects.txt and left in place.
N=${1:-10}
S=~/.local/state/nsai/copro-batch
STYLES=(gucci-trap migos-bounce memphis-hard drill trap-soul-rnb cole-soul boom-bap)
mkdir -p "$S"; touch "$S/rejects.txt" "$S/built.txt"
seed=$(cat "$S/seed" 2>/dev/null || echo 100)
idx=$(cat "$S/idx" 2>/dev/null || echo 0)
echo "== batch $(date -Is) n=$N"
for ((i=0;i<N;i++)); do
  st=${STYLES[$((idx % ${#STYLES[@]}))]}; idx=$((idx+1)); seed=$((seed+1))
  out=$(nice -n 10 copro new "$st" --seed "$seed" 2>&1); rc=$?
  name=$(echo "$out" | grep -oE "~?/?[^ ]*Music/CoPro/v2/[^/ ]+" | head -1 | sed 's#.*/##')
  if [ $rc -ne 0 ] || [ -z "$name" ]; then echo "[$st seed $seed] build failed: $(echo "$out" | tail -1 | cut -c1-120)"; continue; fi
  gate=$(copro check "$name" 2>&1 | grep -m1 "quality gate" | awk '{print $NF}')
  echo "[$st seed $seed] $name gate=$gate"
  if [ "$gate" = "PASS" ]; then echo "$name" >> "$S/built.txt"; else echo "$name $gate" >> "$S/rejects.txt"; fi
  echo $seed > "$S/seed"; echo $idx > "$S/idx"
done
copro listing >/dev/null 2>&1
echo "== done $(date -Is)"
