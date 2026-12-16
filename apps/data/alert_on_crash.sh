#!/bin/sh

alerted_code=$1
log_path=$2
shift 2

stderr_file=$(mktemp)
"$@" 2>"$stderr_file"
code=$?
cat "$stderr_file" >&2
if [ "$code" -eq 0 ] || [ "$code" -eq "$alerted_code" ]; then
    rm -f "$stderr_file"
    exit "$code"
fi

error=$(grep -v '^[[:space:]]*$' "$stderr_file" | tail -n 1 | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g' | cut -c 1-900)
rm -f "$stderr_file"

root=$(cd "$(dirname "$0")/../.." && pwd)
url=$(sed -n 's/^DATA_DISCORD_WEBHOOK_URL=//p' "$root/.env" 2>/dev/null | tail -n 1 | sed 's/^"\(.*\)"$/\1/')
if [ -z "$url" ]; then
    echo "alert_on_crash: DATA_DISCORD_WEBHOOK_URL is not set in $root/.env, alert not sent" >&2
    exit "$code"
fi

job="$(basename "$2") $3"
payload=$(cat <<EOF
{"username": "Data Pipeline", "content": "❌ Data pipeline crashed", "embeds": [{"color": 15158332, "fields": [
{"name": "Job", "value": "\`$job\`", "inline": false},
{"name": "Exit code", "value": "\`$code\`", "inline": false},
{"name": "Error", "value": "\`\`\`\n${error:-no output on stderr}\n\`\`\`", "inline": false},
{"name": "Log", "value": "\`$log_path\`", "inline": false}
]}]}
EOF
)
curl -fsS -m 15 -o /dev/null -H "Content-Type: application/json" -d "$payload" "$url" \
    || echo "alert_on_crash: Discord alert not sent" >&2
exit "$code"
