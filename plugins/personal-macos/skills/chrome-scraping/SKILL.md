---
name: chrome-scraping
description: >-
  Scrape text, HTML, or structured DOM data directly from the currently active Google Chrome tab on macOS. Use when extracting content from authenticated web apps, single-page applications (SPAs like Gemini, ChatGPT, Claude), or active browser sessions where curl, urllib, or headless Chrome fail.
---

# Chrome Scraping (macOS Active Tab)

Extract rendered plain text, full DOM HTML, or cleanly structured Markdown chat archives directly from the currently active Google Chrome tab on macOS without requiring headless browsers, browser automation drivers, or re-authentication.

---

## When to Use This Skill

- Extracting conversations from AI assistants (**Gemini**, **ChatGPT**, **Claude**) open in Google Chrome.
- Archiving long, virtualized Gemini chats with full math ($\LaTeX$), syntax-highlighted code blocks, and markdown tables.
- Scraping authenticated dashboards, web portals, or internal documentation that require active login sessions.
- Reading JavaScript-rendered Single Page Applications (SPAs) where static scrapers (`curl`, `urllib`, `requests`) return blank shells or consent screens.

---

## Mandatory Pre-Scrape Workflow

1. **Prompt the User First**:
   Unless the user has already explicitly confirmed in their prompt that the page is open, always ask the user to open the target page in the active tab of their Google Chrome window and wait for their confirmation before running any scraping script.
2. **Select the Extraction Tool / Format** (`gemini-chat` vs. generic `text` vs. `html` — see guidelines below).
3. **Execute the Script**:
   Run the appropriate helper script with **`BypassSandbox: true`** (required on macOS so Apple Events can reach the Google Chrome application).
4. **Pause & Discuss on Unexpected Behavior (`asoop` Protocol)**:
   If scraping does not work as expected (e.g., missing elements, mangled formulas, or DOM selector changes) and a helper script needs to be adapted, **the agent MUST immediately pause**, report the exact discrepancy, and discuss the proposed changes with the user before modifying any skill files or attempting workarounds.

---

## Which Tool to Prefer When

### 1. Gemini Chat to Markdown (`scrape_gemini_chat.py` — Recommended for Gemini)
Full conversational archiver designed specifically for Google Gemini chats.
- **What it does**:
  - Automatically scrolls through virtualized `<infinite-scroller>` chat history to hydrate and capture all turns.
  - Automatically restores your scroll position after extraction.
  - Emits warnings on `stderr` and inserts `[NOT CAPTURED]` markers in the markdown if any turns fail to load.
  - Converts KaTeX/MathML formulas (`.math-inline`, `.math-display`, `.math-block`) into standard $\LaTeX$ math (`$...$` and `$$...$$`).
  - Downloads embedded images and plots (`http(s)://`, `data:image/...`, and browser `blob:` plots) locally into `<output_dir>/images/` (or `./tmp/images/` when printing to `stdout`) and rewrites Markdown image links to relative local paths.
  - Preserves syntax-highlighted code blocks with detected language and indentation.
  - Formats tables cleanly as GitHub-flavored Markdown.
- **When to prefer**: Archiving or analyzing Gemini conversations.

### 2. Plain Text (`scrape_active_text.sh` — Default for Generic Pages)
Extracts `document.body.innerText`.
- **What it returns**: Clean, human-readable rendered text with all HTML tags stripped out.
- **When to prefer**: Reading articles, wikis, standard documentation, or non-Gemini chat transcripts.

### 3. Full DOM HTML (`scrape_active_html.sh`)
Extracts `document.documentElement.outerHTML`.
- **What it returns**: Live-rendered HTML source tree including DOM tags, attributes, and links.
- **When to prefer**: Extracting hyperlink URLs, image sources, or inspecting CSS selectors for targeted DOM queries.

---

## Available Scripts & Usage

### 1. Gemini Chat Archiver

[scrape_gemini_chat.py](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py):

```bash
# Print clean Markdown of active Gemini tab to stdout
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py

# Auto-scroll and save all turns to a file (default behavior)
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o ./tmp/chat.md

# Specify custom document title
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o ./tmp/chat.md --title "CFD Discussion"

# Disable auto-scrolling (capture only currently mounted turns)
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py --no-scroll -o ./tmp/chat.md

# Adjust settling time (seconds) between scroll steps for slower network connections
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py --settle 1.2 -o ./tmp/chat.md

# Override local directory for downloaded images (default: <output_dir>/images)
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o ./tmp/chat.md --images-dir ./tmp/assets

# Keep remote image URLs without downloading locally
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py -o ./tmp/chat.md --no-download-images
```

---

### 2. Standalone Shell Scripts (Zero Mandatory Arguments)

- **Extract Plain Text**: [scrape_active_text.sh](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_active_text.sh)
  ```bash
  # Print active tab text to stdout
  zsh ~/.gemini/config/skills/chrome-scraping/scripts/scrape_active_text.sh

  # Save active tab text directly to a file
  zsh ~/.gemini/config/skills/chrome-scraping/scripts/scrape_active_text.sh ./tmp/scraped_page.txt
  ```

- **Extract Full HTML**: [scrape_active_html.sh](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_active_html.sh)
  ```bash
  # Print active tab HTML to stdout
  zsh ~/.gemini/config/skills/chrome-scraping/scripts/scrape_active_html.sh

  # Save active tab HTML directly to a file
  zsh ~/.gemini/config/skills/chrome-scraping/scripts/scrape_active_html.sh ./tmp/scraped_page.html
  ```

---

### 3. Generic Python CLI Utility (CSS Selectors & Custom JS)

For targeted DOM extraction, use [scrape_chrome.py](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_chrome.py):

```bash
# Extract plain text from active tab
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_chrome.py -o ./tmp/active_tab.txt

# Extract from a specific CSS selector
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_chrome.py --selector "article.markdown-body"

# Evaluate custom JavaScript in active tab
python3 ~/.gemini/config/skills/chrome-scraping/scripts/scrape_chrome.py --eval "document.title"
```

---

## Reference Materials & Troubleshooting

- [scrape_gemini_chat.py](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_gemini_chat.py) — Auto-scrolling, virtualization-aware Gemini chat archiver to Markdown.
- [scrape_active_text.sh](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_active_text.sh) — Shell script extracting `document.body.innerText` from the active Chrome tab.
- [scrape_active_html.sh](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_active_html.sh) — Shell script extracting `document.documentElement.outerHTML` from the active Chrome tab.
- [scrape_chrome.py](file:///Users/elk/.gemini/config/skills/chrome-scraping/scripts/scrape_chrome.py) — Python CLI utility for active tab extraction (`text`/`html`), CSS selector filtering, and custom JS evaluation.
- [troubleshooting.md](file:///Users/elk/.gemini/config/skills/chrome-scraping/references/troubleshooting.md) — One-time setup (`View > Developer > Allow JavaScript from Apple Events`), macOS Automation permissions, sandbox notes, and clipboard (`pbpaste`) fallback.
