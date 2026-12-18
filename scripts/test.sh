#!/usr/bin/env bash
# Runs the backend tests in parallel groups (developer convenience).
cd "$(dirname "$0")/.."; P=.venv/Scripts/python; D=$(mktemp -d); i=0
run() { i=$((i+1)); timeout 110 $P -m pytest -q -p no:cacheprovider "$@" > $D/$i.txt 2>&1 & }
R=backend/tests/test_browser_read.py; U=backend/tests/test_browser_unsend.py
run backend/tests/test_units.py backend/tests/test_api.py
run $R -k "full_history or incomplete or top_without or during or unsupported"
run $R -k "not (full_history or incomplete or top_without or during or unsupported)"
run $U -k "only_own or confirmation or dry_run"
run $U -k "unmounting or type_filter or pause or too_short"
run $U -k "not (only_own or confirmation or dry_run or unmounting or type_filter or pause or too_short)"
run backend/tests/test_dashboard.py
wait; grep -hE "^E  |^FAILED|^ERROR|passed|failed" $D/*.txt | cut -c1-300
