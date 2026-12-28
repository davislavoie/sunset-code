#!/bin/bash
# tag_job.sh <voter d1|d2|p> <batch b04>: one Haiku tagging pass, skipped when its output is already complete.
V=$1; B=$2; R=/home/dlavoie/Documents/sunset-code; D=$R/analysis_export/buckets/v3
OUT=$D/votes/${V}_${B}.jsonl
N=$(wc -l < $D/batches/${B}_imgs.txt)
[ -f "$OUT" ] && [ "$(wc -l < $OUT)" -ge "$N" ] && exit 0
GUIDE="1. Read the guide: $R/analysis/buckets/TAGGING_v3.md"
case $V in
  d1) CARD="3. Read the data cards (one JSON line per image, matched by \"img\"): $D/batches/${B}_data.jsonl"; HOW="Follow the guide's decision order; use the data card as the guide says.";;
  d2) CARD="3. Read the data cards (one JSON line per image, matched by \"img\"): $D/batches/${B}_data.jsonl"; HOW="Look at the photos first and form your view, then check it against the data card as the guide says.";;
  p)  GUIDE="$GUIDE . You get NO data card: judge from the photos only and ignore the guide's data-card section."; CARD="3. (no data card)"; HOW="Follow the guide's decision order.";;
esac
PROMPT="You are tagging webcam sunset composites by sky type. Work carefully: this builds reference labels.
$GUIDE
2. Read the image list: $D/batches/${B}_imgs.txt
$CARD
4. For EVERY image in the list, open $D/img/<name> with the Read tool and look at all four panels. $HOW
5. Write all results with the Write tool to $OUT: one JSON object per line in the guide's output format, one line per image, none skipped.
Do not read any other files. Reply with only \"done <number of lines written>\"."
cd $D && timeout 1200 claude -p --model haiku --setting-sources project --allowedTools "Read" "Write" --permission-mode acceptEdits --add-dir $R <<< "$PROMPT" > $D/logs/${V}_${B}.log 2>&1
echo "$V $B exit $? lines $(wc -l < $OUT 2>/dev/null)"
