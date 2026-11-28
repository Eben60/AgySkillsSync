#!/usr/bin/env zsh
# scrape_active_html.sh - Extract full rendered DOM HTML from the active Google Chrome tab on macOS.
#
# Usage:
#   ./scrape_active_html.sh                   # Prints extracted HTML to stdout
#   ./scrape_active_html.sh /tmp/output.html  # Writes extracted HTML to file

set -euo pipefail

RESULT=$(osascript -e '
tell application "Google Chrome"
    if not (exists front window) then
        error "No Google Chrome window is currently open."
    end if
    tell active tab of front window
        return execute javascript "document.documentElement.outerHTML"
    end tell
end tell
')

if [[ $# -ge 1 && -n "$1" ]]; then
    printf "%s\n" "$RESULT" > "$1"
    echo "Extracted active tab HTML (${#RESULT} chars) to $1"
else
    printf "%s\n" "$RESULT"
fi

