#!/bin/bash
# adj_job.sh <adj batch a01>: Opus rules on the disputed days in adj/<batch>.jsonl -> rulings/<batch>.jsonl
B=$1; R=/home/dlavoie/Documents/sunset-code; D=$R/analysis_export/buckets/v3
OUT=$D/rulings_blind/$B.jsonl; N=$(wc -l < $D/blind/$B.jsonl)
[ -f "$OUT" ] && [ "$(wc -l < $OUT)" -ge "$N" ] && exit 0
PROMPT="You are the judge of the sky type of webcam sunsets. Be careful and decisive.
1. Read the tagging guide: $R/analysis/buckets/TAGGING_v3.md
2. Read the days: $D/blind/$B.jsonl . Each line has the composite name (img) and its data card (card: GOES satellite, METAR, forecast).
3. For EVERY day, open $D/img/<img> with the Read tool and look closely at all four panels yourself. Decide the sunset type (the guide's 'type', judged on B, C, D) by the guide's rules.
4. Write all rulings with the Write tool to $OUT, one JSON object per line, one per day, none skipped:
{\"img\": \"...\", \"type\": \"<one of the guide's types>\", \"confidence\": \"high|medium|low\", \"reason\": \"<at most 15 words>\"}
Do not read any other files. Reply with only \"done <number of lines written>\"."
cd $D && timeout 1800 claude -p --model opus --setting-sources project --allowedTools "Read" "Write" --permission-mode acceptEdits --add-dir $R <<< "$PROMPT" > $D/logs/blind_$B.log 2>&1
echo "$B exit $? lines $(wc -l < $OUT 2>/dev/null)"
