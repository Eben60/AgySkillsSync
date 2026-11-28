# Chrome Scraping Reference & Troubleshooting Guide

This guide covers macOS security settings, Google Chrome Apple Events permissions, and Antigravity sandbox considerations when scraping content from the currently active Google Chrome tab.

---

## 1. Prerequisites & Configuration

### A. Target Page in Active Chrome Tab
The scraping scripts target the **active tab of the frontmost Google Chrome window**. Before executing any scraping script, ensure the user has opened Google Chrome and focused the relevant tab.

### B. Chrome Developer Setting: "Allow JavaScript from Apple Events"
By default, Google Chrome blocks script-driven DOM access (`execute javascript ...`) to protect user security.

- **How to enable (one-time setup):**
  1. Open **Google Chrome**.
  2. In the top macOS menu bar, navigate to:
     `View` > `Developer` > `Allow JavaScript from Apple Events`.
  3. Ensure the item is checked.

> [!NOTE]
> This setting is stored in Chrome's application preferences and persists across sessions once enabled.

### C. macOS Automation Permissions
When a process (such as VS Code, Terminal, iTerm2, or Antigravity's runner) attempts to send Apple Events to Google Chrome for the first time, macOS triggers a system security prompt:

> *"VS Code" wants access to control "Google Chrome". Allowing control will provide access to documents and data in Google Chrome, and to perform actions within that app.*

- **How to verify or re-enable:**
  1. Open **System Settings**.
  2. Go to **Privacy & Security** > **Automation**.
  3. Locate your host app (e.g. `Visual Studio Code`, `Antigravity`, or `Terminal`).
  4. Ensure the toggle for **Google Chrome** is turned ON.

---

## 2. Antigravity Sandbox Behavior

When running commands inside Antigravity:
- **Standard Sandbox Mode (`BypassSandbox: false`):**
  The sandbox enforces isolation using macOS sandbox profiles. Under sandbox restrictions, Mach IPC and Apple Events to external GUI applications (such as `Google Chrome.app`) are blocked by the OS kernel, resulting in:
  ```text
  operation not permitted
  ```
  or command launch failure.
- **Bypass Sandbox Mode (`BypassSandbox: true`):**
  Elevating the single command to run with `BypassSandbox: true` allows the script to communicate with Google Chrome via Mach IPC / Apple Events.
- **Rule of Thumb:**
  Always run the scraping scripts with `BypassSandbox: true`.

---

## 3. Why Headless Chrome Fails for Authenticated SPAs

When attempting to scrape authenticated web applications (e.g., `gemini.google.com`, `chatgpt.com`, `claude.ai`, internal company wikis):
- Running `Google Chrome --headless=new --dump-dom "<URL>"` launches a clean browser instance with a temporary user data directory.
- It does **not** carry over your logged-in Google profile, authentication tokens, cookies, or session storage.
- Consequently, the headless dump renders a blank page, a cookie consent banner, or a login wall.
- **Querying the active tab of the running Chrome session** reads the live DOM in the tab you already have open, bypassing login gates and loading rendered JavaScript SPAs immediately.

---

## 4. Common Error Codes & Resolutions

| Error Message | Cause | Resolution |
| :--- | :--- | :--- |
| `Executing JavaScript through AppleScript is turned off` | Chrome menu setting disabled | Check `View > Developer > Allow JavaScript from Apple Events` in Chrome. |
| `Not authorized to send Apple events to Google Chrome` | macOS Privacy & Security restriction | Go to `System Settings > Privacy & Security > Automation` and allow access to Google Chrome. |
| `No Google Chrome window is currently open` | Google Chrome is closed or has no open windows | Launch Google Chrome and ensure the target page is open in the active tab. |
| `Operation not permitted` | Sandbox boundary restriction | Run command with `BypassSandbox: true` or write output to a permitted directory. |

---

## 5. Emergency Fallback: Clipboard Extraction

If AppleScript or Chrome permissions cannot be enabled immediately:
1. Switch to the target tab in Google Chrome.
2. Select all content (`⌘A`) and copy (`⌘C`).
3. Read the clipboard directly in the terminal:
   ```bash
   pbpaste > ./tmp/clipboard_dump.txt
   ```
