#!/bin/sh
# Fetch every statute, one request per 10 seconds, waiting in the shell.
#
# Use this in place of a bare `python3 tools/fetch.py` on macOS: Homebrew's
# Python runs as an app bundle, and App Nap stretches its timers when the
# run is in the background, so a 105 minute fetch can take most of a day.
# Here Python fetches one page and exits, and /bin/sleep keeps the delay.
set -u
cd "$(dirname "$0")/.."
python3 tools/fetch.py --catalogue-only || exit 1
while :; do
  NSLAW_CRAWL_DELAY=0 python3 tools/fetch.py --limit 1
  status=$?
  [ "$status" -eq 3 ] && break
  [ "$status" -ne 0 ] && { echo "fetch.py failed with status $status" >&2; exit "$status"; }
  sleep 10
done
echo "FETCH DONE"
