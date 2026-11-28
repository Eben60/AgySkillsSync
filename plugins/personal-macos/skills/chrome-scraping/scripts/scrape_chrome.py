#!/usr/bin/env python3
"""
scrape_chrome.py - Extract content from the currently active Google Chrome tab on macOS.

Assumes the user has already opened the target web page in the active tab of the
frontmost Google Chrome window.

Requirements:
- macOS with Google Chrome running and target tab active.
- Chrome Menu: View > Developer > Allow JavaScript from Apple Events enabled.
- In Antigravity / Agent sandboxes: Run command with BypassSandbox=true.
"""

import argparse
import json
import subprocess
import sys


def run_osascript(script: str) -> str:
    """Execute an AppleScript string using osascript and return stdout."""
    res = subprocess.run(
        ["osascript", "-e", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if res.returncode != 0:
        err = res.stderr.strip()
        if "Allow JavaScript from Apple Events" in err or "turned off" in err:
            sys.stderr.write(
                "\n[ERROR] Chrome blocked JavaScript execution:\n"
                "Please enable: View > Developer > Allow JavaScript from Apple Events in Google Chrome.\n\n"
            )
        elif "Not authorized" in err or "assistive access" in err or "automation" in err.lower():
            sys.stderr.write(
                "\n[ERROR] macOS Automation permission denied:\n"
                "Please grant Terminal / IDE permission to control Google Chrome in:\n"
                "System Settings > Privacy & Security > Automation\n\n"
            )
        raise RuntimeError(f"osascript failed (code {res.returncode}): {err}")
    return res.stdout


def build_js_expression(format_type: str, selector: str = None, custom_eval: str = None) -> str:
    """Construct JavaScript snippet to execute inside the active tab."""
    if custom_eval:
        return custom_eval
    if selector:
        if format_type == "html":
            return f"(() => {{ const el = document.querySelector({json.dumps(selector)}); return el ? el.outerHTML : 'SELECTOR_NOT_FOUND'; }})()"
        return f"(() => {{ const el = document.querySelector({json.dumps(selector)}); return el ? el.innerText : 'SELECTOR_NOT_FOUND'; }})()"

    if format_type == "html":
        return "document.documentElement.outerHTML"
    return "document.body.innerText"


def extract_active_tab(js_code: str = "document.body.innerText") -> str:
    """Run JavaScript inside the active tab of the front Chrome window."""
    escaped_js = json.dumps(js_code)

    script = f"""
    tell application "Google Chrome"
        if not (exists front window) then
            return "ERROR_NO_CHROME_WINDOW"
        end if
        tell active tab of front window
            try
                return execute javascript {escaped_js}
            on error errMsg
                return "ERROR: " & errMsg
            end try
        end tell
    end tell
    """

    result = run_osascript(script)
    if result.startswith("ERROR: Executing JavaScript through AppleScript is turned off"):
        sys.stderr.write(
            "\n[ERROR] Chrome blocked JavaScript execution:\n"
            "Enable in Chrome: View > Developer > Allow JavaScript from Apple Events\n\n"
        )
        raise RuntimeError(result.strip())
    elif result.strip() == "ERROR_NO_CHROME_WINDOW":
        raise LookupError("No Google Chrome window is currently open.")
    elif result.startswith("ERROR:"):
        raise RuntimeError(result.strip())

    return result


def main():
    parser = argparse.ArgumentParser(
        description="Scrape text, HTML, or DOM evaluation from the currently active Google Chrome tab on macOS."
    )
    parser.add_argument(
        "--format", "-f",
        choices=["text", "html"],
        default="text",
        help="Content format to extract from the active tab: 'text' (default) or 'html'"
    )
    parser.add_argument("--selector", "-s", help="Optional CSS selector to extract a specific DOM element")
    parser.add_argument("--eval", "-e", help="Optional custom JavaScript expression to evaluate in the active tab")
    parser.add_argument("--output", "-o", help="Write extracted output to file path instead of stdout")

    args = parser.parse_args()
    js = build_js_expression(args.format, selector=args.selector, custom_eval=args.eval)

    try:
        content = extract_active_tab(js_code=js)
    except Exception as e:
        sys.exit(f"[ERROR] {e}")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"Successfully extracted {len(content)} characters from active tab to {args.output}")
    else:
        print(content)


if __name__ == "__main__":
    main()
