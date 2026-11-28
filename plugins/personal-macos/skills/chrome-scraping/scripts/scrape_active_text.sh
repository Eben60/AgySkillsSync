#!/usr/bin/env zsh
# scrape_active_text.sh - Extract rendered plain text from the active Google Chrome tab on macOS.
#
# Usage:
#   ./scrape_active_text.sh                  # Prints extracted text to stdout
#   ./scrape_active_text.sh /tmp/output.txt  # Writes extracted text to file

set -euo pipefail

RESULT=$(osascript -e '
tell application "Google Chrome"
    if not (exists front window) then
        error "No Google Chrome window is currently open."
    end if
    tell active tab of front window
        return execute javascript "document.body.innerText"
    end tell
end tell
')

if [[ $# -ge 1 && -n "$1" ]]; then
    printf "%s\n" "$RESULT" > "$1"
    echo "Extracted active tab text (${#RESULT} chars) to $1"
else
    printf "%s\n" "$RESULT"
fi

