#!/usr/bin/env python3
"""
scrape_gemini_chat.py - Scrape and format an active Google Chrome Gemini chat to Markdown.

Gemini virtualizes long chats: turns far from the viewport are unmounted (kept as empty
placeholders) and older history is loaded lazily. By default this script therefore scrolls
the chat from the top to the bottom, collecting each turn as it loads, then restores the
original scroll position. If any turn could not be captured, a warning is printed and the
Markdown file contains an explicit marker for it.

Requirements:
- macOS with Google Chrome running and the target Gemini tab active.
- Chrome Menu: View > Developer > Allow JavaScript from Apple Events enabled.
- Requires macOS Apple Events execution (BypassSandbox: true in agent sandbox environments).

Usage:
    # Print Markdown of active Gemini tab to stdout
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py

    # Save to a Markdown file
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o /path/to/chat.md

    # Specify a custom title
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o /path/to/chat.md --title "WaterLily CFD Simulation"

    # Do not scroll the page (only turns currently loaded in the page are captured)
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py --no-scroll

    # Wait longer after each scroll step on slow connections
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py --settle 1.5

    # Scrape even if the active tab does not look like a Gemini page
    python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py --force
"""

import argparse
import base64
from html.parser import HTMLParser
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

# Gemini's DOM uses internal element names that may change with UI updates.
# If scraping returns no turns, check these selectors first.
TURN_CONTAINER_SELECTOR = ".conversation-container"
USER_QUERY_SELECTOR = "user-query"
MODEL_RESPONSE_SELECTOR = "message-content"

# Auto-scroll tuning.
DEFAULT_SETTLE_SECONDS = 0.6   # wait after each scroll step for Gemini to mount content
MAX_LOAD_ROUNDS = 40           # max scroll-to-top rounds while older history is loading
STABLE_ROUNDS = 2              # unchanged turn count in this many rounds => start reached
MAX_HYDRATE_POLLS = 6          # polls per turn while waiting for it to mount

# HTML void elements never have an end tag, so they must not affect depth counters.
VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)

# Raw strings: '\n' below is passed to JavaScript as the two characters backslash + n.
# Every turn is a container element with a stable id, so turns can be tracked across scroll
# steps and a missing response cannot shift the pairing of later turns.
JS_HELPERS = r"""
const CONTAINER_SEL = __CONTAINER_SEL__;
const USER_SEL = __USER_SEL__;
const MODEL_SEL = __MODEL_SEL__;
const ARG = __ARG__;

const containers = () => Array.from(document.querySelectorAll(CONTAINER_SEL));

const userText = (c) => {
    const uq = c.querySelector(USER_SEL);
    if (!uq) return '';
    const lines = Array.from(uq.querySelectorAll('.query-text-line'))
        .map(e => e.innerText.trim())
        .filter(Boolean);
    if (lines.length) return lines.join('\n');
    const textEl = uq.querySelector('.query-text');
    return textEl ? textEl.innerText.trim() : '';
};

const scrollParent = (el) => {
    let p = el.parentElement;
    while (p) {
        const oy = getComputedStyle(p).overflowY;
        if ((oy === 'auto' || oy === 'scroll') && p.scrollHeight > p.clientHeight + 1) return p;
        p = p.parentElement;
    }
    return document.scrollingElement;
};

const topOf = (sp) => (sp === document.scrollingElement ? 0 : sp.getBoundingClientRect().top);
"""

JS_SNAPSHOT = r"""
const url = window.location.href || '';
const serializeModel = (m) => {
    if (!m || (!m.innerText.trim() && !m.querySelector('img'))) return null;
    const clone = m.cloneNode(true);
    const liveImgs = Array.from(m.querySelectorAll('img'));
    const cloneImgs = Array.from(clone.querySelectorAll('img'));
    liveImgs.forEach((img, idx) => {
        const src = img.getAttribute('src') || img.src || '';
        if (src.startsWith('blob:') && img.complete && img.naturalWidth > 0 && cloneImgs[idx]) {
            try {
                const canvas = document.createElement('canvas');
                canvas.width = img.naturalWidth;
                canvas.height = img.naturalHeight;
                canvas.getContext('2d').drawImage(img, 0, 0);
                cloneImgs[idx].setAttribute('src', canvas.toDataURL('image/png'));
            } catch (e) {}
        }
    });
    return clone.innerHTML;
};
return JSON.stringify({
    isGemini: url.includes('gemini.google.com'),
    title: document.title || '',
    url: url,
    turns: containers().map(c => {
        const m = c.querySelector(MODEL_SEL);
        return { id: c.id, user: userText(c) || null, model: serializeModel(m) };
    })
});
"""

# ARG = {id: <container id>, top: <bool>}
JS_SCROLL_TO = r"""
const c = containers().find(x => x.id === ARG.id);
if (!c) return JSON.stringify(false);
c.scrollIntoView({ block: 'start' });
if (ARG.top) { scrollParent(c).scrollTop = 0; }
return JSON.stringify(true);
"""

JS_GET_VIEW_STATE = r"""
const cs = containers();
if (!cs.length) return JSON.stringify(null);
const sp = scrollParent(cs[0]);
const base = topOf(sp);
const anchor = cs.find(c => c.getBoundingClientRect().bottom > base + 1) || cs[cs.length - 1];
return JSON.stringify({
    atBottom: (sp.scrollHeight - sp.scrollTop - sp.clientHeight) < 50,
    anchorId: anchor.id,
    anchorOffset: anchor.getBoundingClientRect().top - base
});
"""

# ARG = state returned by JS_GET_VIEW_STATE
JS_RESTORE_VIEW = r"""
const cs = containers();
if (!cs.length || !ARG) return JSON.stringify(false);
const sp = scrollParent(cs[0]);
if (ARG.atBottom) {
    sp.scrollTop = sp.scrollHeight;
} else {
    const a = cs.find(c => c.id === ARG.anchorId);
    if (a) { sp.scrollTop += a.getBoundingClientRect().top - topOf(sp) - ARG.anchorOffset; }
}
return JSON.stringify(true);
"""


def log(message: str):
    """Write a progress/diagnostic line to stderr (stdout is reserved for Markdown output)."""
    sys.stderr.write(message + "\n")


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


def build_js(body: str, arg=None) -> str:
    """Assemble a self-contained JS expression from shared helpers, a body, and a JSON argument."""
    js = JS_HELPERS + body
    js = (
        js.replace("__CONTAINER_SEL__", json.dumps(TURN_CONTAINER_SELECTOR))
        .replace("__USER_SEL__", json.dumps(USER_QUERY_SELECTOR))
        .replace("__MODEL_SEL__", json.dumps(MODEL_RESPONSE_SELECTOR))
        .replace("__ARG__", json.dumps(arg))
    )
    return "(() => {\n" + js + "\n})()"


def chrome_eval(body: str, arg=None):
    """Run a JS body in the active Chrome tab and return its JSON-decoded result."""
    escaped_js = json.dumps(build_js(body, arg))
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

    raw_output = run_osascript(script)
    if raw_output.startswith("ERROR: Executing JavaScript through AppleScript is turned off"):
        sys.stderr.write(
            "\n[ERROR] Chrome blocked JavaScript execution:\n"
            "Enable in Chrome: View > Developer > Allow JavaScript from Apple Events\n\n"
        )
        raise RuntimeError(raw_output.strip())
    elif raw_output.strip() == "ERROR_NO_CHROME_WINDOW":
        raise LookupError("No Google Chrome window is currently open.")
    elif raw_output.startswith("ERROR:"):
        raise RuntimeError(raw_output.strip())

    try:
        return json.loads(raw_output)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Failed to parse JSON response from Chrome: {exc}\nRaw: {raw_output[:200]}")


def collect_chat(initial: dict, auto_scroll: bool, settle: float) -> dict:
    """Collect all turns of the chat, scrolling through it to load virtualized turns.

    Returns a dict with keys isGemini, title, url, turns (ordered, each with id/user/model),
    and warnings (human-readable strings describing anything that was not captured).
    """
    store = {}   # container id -> {"user": str|None, "model": html|None}
    order = []   # container ids in document order, from the latest snapshot
    warnings = []

    def merge(snap: dict):
        nonlocal order
        for t in snap["turns"]:
            entry = store.setdefault(t["id"], {"user": None, "model": None})
            if t["user"]:
                entry["user"] = t["user"]
            if t["model"]:
                entry["model"] = t["model"]
        order = [t["id"] for t in snap["turns"]]

    merge(initial)
    start_confirmed = False

    if auto_scroll:
        view_state = chrome_eval(JS_GET_VIEW_STATE)
        log("[scroll] Scrolling through the chat to load all turns "
            "(your scroll position will be restored)...")
        try:
            # Phase 1: scroll to the top until no older turns are loaded any more.
            prev_count = len(order)
            stable = 0
            for round_no in range(1, MAX_LOAD_ROUNDS + 1):
                chrome_eval(JS_SCROLL_TO, {"id": order[0], "top": True})
                time.sleep(settle)
                snap = chrome_eval(JS_SNAPSHOT)
                merge(snap)
                if len(order) == prev_count:
                    stable += 1
                else:
                    log(f"[scroll] Loaded older history: {len(order)} turns in the page")
                    prev_count = len(order)
                    stable = 0
                if stable >= STABLE_ROUNDS:
                    start_confirmed = True
                    break

            # Phase 2: walk from the top to the bottom, collecting each turn as it mounts.
            ids = list(order)
            for pos, cid in enumerate(ids, start=1):
                chrome_eval(JS_SCROLL_TO, {"id": cid, "top": False})
                for _ in range(MAX_HYDRATE_POLLS):
                    time.sleep(settle)
                    snap = chrome_eval(JS_SNAPSHOT)
                    merge(snap)
                    turn = next((t for t in snap["turns"] if t["id"] == cid), None)
                    if turn and turn["user"] and turn["model"]:
                        break
                log(f"[scroll] Turn {pos}/{len(ids)} processed")
        finally:
            # Always put the user's view back, even on errors or Ctrl-C.
            for _ in range(2):
                try:
                    chrome_eval(JS_RESTORE_VIEW, view_state)
                except Exception:
                    break
                time.sleep(0.5)

        if not start_confirmed:
            warnings.append(
                "Could not confirm that the start of the conversation was reached "
                "(older history may still be loading); earlier turns may be missing."
            )
    else:
        log("[NOTE] Auto-scroll disabled: older turns that are not loaded in the page "
            "cannot be detected.")

    turns = [{"id": cid, **store.get(cid, {"user": None, "model": None})} for cid in order]

    missing = [i for i, t in enumerate(turns, start=1) if not t["user"] and not t["model"]]
    partial = [i for i, t in enumerate(turns, start=1) if bool(t["user"]) != bool(t["model"])]
    if missing:
        warnings.append(
            f"{len(missing)} of {len(turns)} turn(s) could not be loaded and are NOT included "
            f"(turn positions: {', '.join(map(str, missing))}). Scroll through the chat manually "
            "and re-run, or increase --settle."
        )
    if partial:
        warnings.append(
            f"Turn(s) {', '.join(map(str, partial))} have a query without a response or a response "
            "without a query (still generating, failed, or only partially loaded)."
        )

    return {
        "isGemini": initial["isGemini"],
        "title": initial["title"],
        "url": initial["url"],
        "turns": turns,
        "warnings": warnings,
    }


class ImageDownloader:
    """Download remote or data-URI images to a local directory and return Markdown paths."""

    def __init__(self, images_dir: str, md_rel_prefix: str, file_prefix: str = "image"):
        self.images_dir = images_dir
        self.md_rel_prefix = md_rel_prefix.rstrip("/")
        self.file_prefix = self._slugify(file_prefix) or "image"
        self.cache = {}       # src -> relative markdown path
        self.used_names = set()
        self.counter = 0

    @staticmethod
    def _slugify(text: str, max_len: int = 60) -> str:
        cleaned = re.sub(r",?\s*ai generated\b", "", text, flags=re.IGNORECASE)
        slug = re.sub(r"[^a-z0-9]+", "-", cleaned.lower()).strip("-")
        return slug[:max_len].strip("-")

    @staticmethod
    def _detect_ext(data: bytes, content_type: str = "", url: str = "") -> str:
        ct = (content_type or "").lower().split(";")[0].strip()
        if ct == "image/jpeg" or data.startswith(b"\xff\xd8\xff"):
            return ".jpg"
        if ct == "image/png" or data.startswith(b"\x89PNG\r\n\x1a\n"):
            return ".png"
        if ct == "image/webp" or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
            return ".webp"
        if ct == "image/gif" or data.startswith((b"GIF87a", b"GIF89a")):
            return ".gif"
        if ct == "image/svg+xml" or b"<svg" in data[:256]:
            return ".svg"
        path = urllib.parse.urlparse(url).path.lower()
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"):
            if path.endswith(ext):
                return ".jpg" if ext == ".jpeg" else ext
        return ".jpg"

    @staticmethod
    def _fetch_bytes(src: str) -> tuple[bytes, str]:
        if src.startswith("data:image/"):
            header, payload = src.split(",", 1)
            ct = header[5:].split(";")[0]
            if ";base64" in header:
                return base64.b64decode(payload), ct
            return urllib.parse.unquote_to_bytes(payload), ct

        req = urllib.request.Request(src, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except Exception:
            res = subprocess.run(
                ["curl", "-sLf", "--max-time", "15", "-A", "Mozilla/5.0", src],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if res.returncode == 0 and res.stdout:
                return res.stdout, ""
            raise

    def resolve(self, src: str, alt: str) -> str:
        if src in self.cache:
            return self.cache[src]

        try:
            data, content_type = self._fetch_bytes(src)
            if not data:
                raise ValueError("empty image payload")
        except Exception as exc:
            log(f"[WARNING] Could not download image ({exc}); keeping original reference.")
            return src

        self.counter += 1
        ext = self._detect_ext(data, content_type, src)
        alt_slug = self._slugify(alt) if alt and alt.lower() != "image" else ""
        base = alt_slug or f"{self.file_prefix}-{self.counter}"
        filename = f"{base}{ext}"
        if filename in self.used_names:
            filename = f"{base}-{self.counter}{ext}"
        self.used_names.add(filename)

        os.makedirs(self.images_dir, exist_ok=True)
        out_path = os.path.join(self.images_dir, filename)
        with open(out_path, "wb") as f:
            f.write(data)

        rel_path = f"{self.md_rel_prefix}/{filename}" if self.md_rel_prefix else filename
        self.cache[src] = rel_path
        return rel_path


class GeminiHtmlToMarkdown(HTMLParser):
    """Parses Gemini's rendered HTML into clean, well-formatted Markdown."""

    def __init__(self, image_resolver=None):
        # convert_charrefs=True: entities in text and attribute values are decoded by the parser.
        super().__init__(convert_charrefs=True)
        self.image_resolver = image_resolver
        self.output = []
        self.skip_depth = 0

        # Code block tracking
        self.in_code_block = False
        self.code_lang = ""
        self.code_text = []
        self.in_code_header = False
        self.code_header_depth = 0

        # Math tracking (KaTeX / MathML)
        self.math_depth = 0
        self.math_tex = ""
        self.is_math_display = False

        # Table tracking
        self.in_table = False
        self.table_rows = []
        self.current_row = []
        self.current_cell = None

        # Link tracking
        self.in_link = False
        self.link_href = ""
        self.link_text = []

        # Image caption tracking
        self.caption_depth = 0
        self.caption_text = []

        # Inline formatting depth counters (nested tags emit markers only once)
        self.bold_depth = 0
        self.italic_depth = 0
        self.code_depth = 0

        self.list_stack = []
        self.just_started_li = False

    def emit(self, text: str):
        """Append text to the active container (caption, link text, table cell, or output list)."""
        if self.caption_depth > 0:
            self.caption_text.append(text)
        elif self.in_link:
            self.link_text.append(text)
        elif self.in_table:
            if self.current_cell is not None:
                self.current_cell.append(text)
        else:
            self.output.append(text)

    def _handle_void(self, tag, attrs_dict, classes):
        """Handle void elements (no end tag, no depth tracking)."""
        if self.skip_depth > 0 or self.math_depth > 0 or self.in_code_block:
            return
        if tag == "br":
            self.emit("  \n")
        elif tag == "hr":
            self.emit("\n\n---\n\n")
        elif tag == "img":
            if "katex-svg" in classes or "sparkle-image" in classes:
                return
            alt = attrs_dict.get("alt") or "image"
            src = attrs_dict.get("src") or ""
            if src.startswith(("http://", "https://", "data:image/")):
                resolved_src = self.image_resolver(src, alt) if self.image_resolver else src
                if not resolved_src.startswith("data:"):
                    self.emit(f"\n\n![{alt}]({resolved_src})\n\n")
                else:
                    self.emit(f"[image: {alt}]")
            else:
                self.emit(f"[image: {alt}]")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        classes = attrs_dict.get("class", "").split()

        if tag in VOID_TAGS:
            self._handle_void(tag, attrs_dict, classes)
            return

        # Code block header tracking by nesting depth (header may contain nested elements)
        if self.in_code_header:
            self.code_header_depth += 1
        elif self.in_code_block and "code-block-decoration" in classes:
            self.in_code_header = True
            self.code_header_depth = 1

        # Math handling via data-math attribute (KaTeX); value is already entity-decoded
        if self.math_depth > 0:
            self.math_depth += 1
            return

        math_content = attrs_dict.get("data-math")
        if math_content and (
            "math-inline" in classes
            or "math-display" in classes
            or "math-block" in classes
            or "katex" in classes
        ):
            self.is_math_display = "math-display" in classes or "math-block" in classes
            self.math_tex = math_content
            self.math_depth = 1
            return

        # UI elements to skip completely (preserve button.image-button as it wraps figures)
        is_button_to_skip = tag == "button" and "image-button" not in classes
        if is_button_to_skip or tag in [
            "gem-icon-button",
            "gem-icon",
            "mat-icon",
            "source-footnote",
            "source-inline-chip",
            "sources-carousel-inline",
            "default-player",
            "single-video",
            "elicitations",
        ] or any(
            c in [
                "luminous-actions-container",
                "buttons",
                "cdk-visually-hidden",
                "screen-reader-user-query-label",
                "tool-attribution-header-container",
                "elicitations",
                "elicitations-container",
                "katex-html",
            ]
            for c in classes
        ):
            self.skip_depth += 1
            return

        if self.skip_depth > 0:
            self.skip_depth += 1
            return

        # Image caption tracking
        if self.caption_depth > 0:
            self.caption_depth += 1
            return
        if "caption" in classes or "hero-caption" in classes:
            self.caption_depth = 1
            self.caption_text = []
            return

        if tag == "code-block":
            self.in_code_block = True
            self.code_lang = ""
            self.code_text = []
            return

        if self.in_code_block:
            return

        # Table handling
        if tag == "table":
            self.in_table = True
            self.table_rows = []
            return
        elif tag == "tr" and self.in_table:
            self.current_row = []
            return
        elif tag in ["th", "td"] and self.in_table:
            self.current_cell = []
            return

        # Link handling
        if tag == "a":
            self.in_link = True
            self.link_href = attrs_dict.get("href", "")
            self.link_text = []
            return

        # List handling (4-space indent per level works for both bullet and ordered lists)
        if tag in ["ul", "ol"]:
            self.list_stack.append((tag, 0))
            self.emit("\n")
            return
        elif tag == "li":
            indent = "    " * max(0, len(self.list_stack) - 1)
            if self.list_stack and self.list_stack[-1][0] == "ol":
                idx = self.list_stack[-1][1] + 1
                self.list_stack[-1] = ("ol", idx)
                self.emit(f"\n{indent}{idx}. ")
            else:
                self.emit(f"\n{indent}- ")
            self.just_started_li = True
            return

        # Headings
        if tag in ["h1", "h2", "h3", "h4"]:
            level = int(tag[1])
            self.emit("\n\n" + "#" * level + " ")
            return

        # Paragraphs
        if tag == "p":
            if not self.just_started_li:
                self.emit("\n\n")
            self.just_started_li = False
            return

        # Inline formatting (marker emitted only for the outermost nested tag)
        if tag in ["b", "strong"]:
            self.bold_depth += 1
            if self.bold_depth == 1:
                self.emit("**")
        elif tag in ["i", "em"]:
            self.italic_depth += 1
            if self.italic_depth == 1:
                self.emit("*")
        elif tag == "code":
            self.code_depth += 1
            if self.code_depth == 1:
                self.emit("`")

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return

        if self.in_code_header:
            self.code_header_depth -= 1
            if self.code_header_depth <= 0:
                self.in_code_header = False

        if self.math_depth > 0:
            self.math_depth -= 1
            if self.math_depth == 0:
                tex = self.math_tex.strip()
                if self.is_math_display:
                    self.emit(f"\n\n$${tex}$$\n\n")
                else:
                    self.emit(f"${tex}$")
                self.math_tex = ""
            return

        if self.skip_depth > 0:
            self.skip_depth -= 1
            return

        if self.caption_depth > 0:
            self.caption_depth -= 1
            if self.caption_depth == 0:
                cap = " ".join("".join(self.caption_text).split())
                if cap:
                    self.emit(f"\n*{cap}*\n\n")
                self.caption_text = []
            return

        if tag == "code-block":
            self.in_code_block = False
            code_content = "".join(self.code_text).rstrip()
            lang = self.code_lang.lower().strip()
            self.emit(f"\n\n```{lang}\n{code_content}\n```\n\n")
            return

        if self.in_code_block:
            return

        if tag in ["th", "td"] and self.in_table:
            if self.current_cell is not None:
                cell_str = "".join(self.current_cell).strip().replace("\n", " ").replace("|", "\\|")
                self.current_row.append(cell_str)
            self.current_cell = None
            return
        elif tag == "tr" and self.in_table:
            if self.current_row:
                self.table_rows.append(self.current_row)
            return
        elif tag == "table":
            self.in_table = False
            formatted_table = self.format_table(self.table_rows)
            self.output.append("\n\n" + formatted_table + "\n\n")
            return

        if tag == "a" and self.in_link:
            self.in_link = False
            text = "".join(self.link_text).strip()
            text = re.sub(r"^Open in\s+", "", text)
            if text and self.link_href:
                self.emit(f"[{text}]({self.link_href})")
            elif text:
                self.emit(text)
            return

        if tag in ["ul", "ol"]:
            if self.list_stack:
                self.list_stack.pop()
            self.emit("\n")
            return

        if tag in ["b", "strong"] and self.bold_depth > 0:
            self.bold_depth -= 1
            if self.bold_depth == 0:
                self.emit("**")
        elif tag in ["i", "em"] and self.italic_depth > 0:
            self.italic_depth -= 1
            if self.italic_depth == 0:
                self.emit("*")
        elif tag == "code" and self.code_depth > 0:
            self.code_depth -= 1
            if self.code_depth == 0:
                self.emit("`")

    def handle_data(self, data):
        if self.skip_depth > 0 or self.math_depth > 0:
            return

        if self.in_code_header:
            if not self.code_lang and data.strip():
                self.code_lang = data.strip()
            return

        if self.in_code_block:
            self.code_text.append(data)
            return

        if data.strip():
            self.just_started_li = False

        self.emit(data)

    def format_table(self, rows) -> str:
        """Format rows of cell strings into a Markdown table (first row is the header)."""
        if not rows:
            return ""
        headers = rows[0]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        for row in rows[1:]:
            cols = list(row)
            while len(cols) < len(headers):
                cols.append("")
            lines.append("| " + " | ".join(cols[: len(headers)]) + " |")
        return "\n".join(lines)

    def get_markdown(self) -> str:
        """Return cleaned Markdown."""
        text = "".join(self.output)
        # Collapse consecutive duplicate markdown links
        text = re.sub(r"(\[[^\]]+\]\([^\)]+\))\s*\1+", r"\1", text)
        # Clean excessive newlines
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def build_markdown_document(chat_data: dict, custom_title: str = None, image_resolver=None) -> str:
    """Format extracted chat turns into a cohesive Markdown document."""
    raw_title = chat_data.get("title", "Gemini Conversation")
    # Strip typical browser title suffixes
    clean_title = re.sub(r"\s*-\s*Google Gemini\s*$", "", raw_title).strip()
    title = custom_title or clean_title or "Gemini Conversation"
    url = chat_data.get("url", "")

    turns = chat_data.get("turns", [])
    warnings = chat_data.get("warnings", [])

    lines = [
        f"# {title}",
        "",
    ]
    if url:
        lines.append(f"> **Source:** [{clean_title or 'Google Gemini Chat'}]({url})")
        lines.append("")
    if warnings:
        lines.append("> **WARNING: this export is incomplete.**")
        for warning in warnings:
            lines.append(f"> - {warning}")
        lines.append("")
    lines.append("---")
    lines.append("")

    for turn_num, turn in enumerate(turns, start=1):
        lines.append(f"## Turn {turn_num}")
        lines.append("")

        user_text = turn.get("user")
        model_html = turn.get("model")

        if not user_text and not model_html:
            lines.append("> **[NOT CAPTURED]** This turn's content was not loaded in the page when scraping.\n")
            lines.append("---\n")
            continue

        if user_text:
            lines.append(f"### User\n\n{user_text.strip()}\n")

        if model_html:
            parser = GeminiHtmlToMarkdown(image_resolver=image_resolver)
            parser.feed(model_html)
            parser.close()
            lines.append(f"### Gemini\n\n{parser.get_markdown()}\n")

        lines.append("---\n")

    return "\n".join(lines).strip() + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Scrape and format the currently active Google Chrome Gemini chat to Markdown."
    )
    parser.add_argument(
        "--output", "-o",
        help="Path to write output Markdown file (default: stdout)"
    )
    parser.add_argument(
        "--title", "-t",
        help="Custom title override for the Markdown document"
    )
    parser.add_argument(
        "--images-dir",
        help="Directory to save downloaded images (default: <output_dir>/images or ./tmp/images)"
    )
    parser.add_argument(
        "--no-download-images",
        action="store_true",
        help="Keep remote image URLs instead of downloading images locally"
    )
    parser.add_argument(
        "--no-scroll",
        action="store_true",
        help="Do not scroll the page; capture only turns that are currently loaded"
    )
    parser.add_argument(
        "--settle",
        type=float,
        default=DEFAULT_SETTLE_SECONDS,
        help=f"Seconds to wait after each scroll step (default: {DEFAULT_SETTLE_SECONDS})"
    )
    parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="Scrape even if the active tab URL does not look like a Gemini page"
    )

    args = parser.parse_args()

    try:
        initial = chrome_eval(JS_SNAPSHOT)
    except Exception as exc:
        sys.exit(f"[ERROR] {exc}")

    if not initial.get("isGemini") and not args.force:
        sys.exit(
            f"[ERROR] Active Chrome tab does not look like a Gemini page: {initial.get('url')}\n"
            "Open the Gemini chat in the active tab, or pass --force to scrape anyway."
        )

    if not initial.get("turns"):
        sys.exit(
            "[ERROR] No conversation turns found in active Chrome tab.\n"
            "If this is a Gemini chat, its DOM may have changed; check TURN_CONTAINER_SELECTOR "
            f"('{TURN_CONTAINER_SELECTOR}'), USER_QUERY_SELECTOR ('{USER_QUERY_SELECTOR}') and "
            f"MODEL_RESPONSE_SELECTOR ('{MODEL_RESPONSE_SELECTOR}')."
        )

    try:
        chat_data = collect_chat(initial, auto_scroll=not args.no_scroll, settle=args.settle)
    except Exception as exc:
        sys.exit(f"[ERROR] {exc}")

    for warning in chat_data["warnings"]:
        log(f"[WARNING] {warning}")

    image_resolver = None
    downloader = None
    if not args.no_download_images:
        if args.output:
            out_dir = os.path.dirname(os.path.abspath(args.output))
            images_dir = os.path.abspath(args.images_dir) if args.images_dir else os.path.join(out_dir, "images")
            md_rel_prefix = os.path.relpath(images_dir, out_dir).replace(os.sep, "/")
            file_prefix = os.path.splitext(os.path.basename(args.output))[0]
        else:
            images_dir = args.images_dir or os.path.join(".", "tmp", "images")
            md_rel_prefix = images_dir.replace(os.sep, "/")
            file_prefix = args.title or chat_data.get("title") or "gemini"
        downloader = ImageDownloader(images_dir=images_dir, md_rel_prefix=md_rel_prefix, file_prefix=file_prefix)
        image_resolver = downloader.resolve

    md_output = build_markdown_document(chat_data, custom_title=args.title, image_resolver=image_resolver)
    total = len(chat_data["turns"])

    if args.output:
        # Ensure parent directory exists (e.g. ./tmp/)
        parent = os.path.dirname(args.output)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(md_output)
        captured = sum(1 for t in chat_data["turns"] if t["user"] or t["model"])
        img_msg = f", {downloader.counter} image(s)" if downloader and downloader.counter else ""
        print(f"Scraped {captured} of {total} turns ({len(md_output)} chars{img_msg}) to {args.output}")
    else:
        sys.stdout.write(md_output)


if __name__ == "__main__":
    main()

