#!/usr/bin/env bash
# Run the unit tests; on failure put the end of each failing test's report on the run's summary page, readable without a login.
# usage: run-tests.sh PYTHON [WRAPPER...]
set -uo pipefail
python="$1"; shift
log="$(mktemp)"
"$@" "$python" -m unittest discover -s tests -v > "$log" 2>&1
code=$?
cat "$log"
if [ "$code" -ne 0 ]; then
  "$python" - "$log" <<'PY'
import re, sys
text = open(sys.argv[1], errors="replace").read()
parts = re.split(r"\n={60,}\n", text)[1:]
for part in parts[:9]:
    title = part.splitlines()[0]
    body = part.split("\n\nRan ")[0][-1500:]
    print(f"::error title={title[:100].replace(':', ' ').replace(',', ' ')}::" + body.replace("%", "%25").replace("\n", "%0A"))
print(f"::error::{len(parts)} failing: " + "; ".join(p.splitlines()[0] for p in parts)[:3000])
if not parts:
    print("::error::no test report:%0A" + text[-1500:].replace("%", "%25").replace("\n", "%0A"))
PY
fi
grep -E "^folder_path after|^Ran |skipped=" "$log" | while IFS= read -r line; do echo "::notice::$line"; done
exit "$code"
