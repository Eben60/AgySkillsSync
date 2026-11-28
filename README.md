# SkillsSync

Personal Antigravity plugins—global rules (`AGENTS.md`) and skills—synced across macOS, Windows 11, and Linux via Git.

## Repository Layout

```text
plugins/
├── personal-core/    # Shared global rules (AGENTS.md) and writing-clearly-and-concisely
├── personal-julia/   # julia-coding-conventions, julia-development-workflow, julia-testing-guidelines
├── personal-docs/    # markdown-to-docx (requires Pandoc; optional LibreOffice + Ghostscript)
├── personal-macos/   # macOS safe-deletion rule and chrome-scraping
├── personal-win11/   # Windows 11 safe-deletion rule (Recycle Bin)
└── personal-linux/   # Linux / WSL safe-deletion rule (gio trash / trash-put)
```

## Setup on a Machine

1. Clone this repository to your local internal disk.
2. Copy `plugins.json.example` to your machine's global Antigravity config directory:
   - **macOS / Linux / WSL**: `~/.gemini/config/plugins.json`
   - **Windows 11**: `C:\Users\<username>\.gemini\config\plugins.json`
3. Replace `/absolute/path/to/SkillsSync/plugins` with the absolute path to your local clone's `plugins/` folder (on Windows, use forward slashes such as `C:/Users/<username>/SkillsSync/plugins`).
4. Set `include_only` to the plugins appropriate for that machine:
   - **macOS**: `["personal-core", "personal-julia", "personal-docs", "personal-macos"]`
   - **Windows 11**: `["personal-core", "personal-julia", "personal-win11"]` (add `"personal-docs"` once Pandoc is installed)
   - **Linux / WSL**: `["personal-core", "personal-julia", "personal-linux"]` (add `"personal-docs"` once Pandoc is installed)
5. Run **Developer: Reload Window** (or restart Antigravity) so the new `plugins.json` takes effect.

> **Note:** Remove or back up any duplicate loose copies in `~/.gemini/config/AGENTS.md` and `~/.gemini/config/skills/` once your plugins load, so rules are not injected twice and loose skills do not shadow the plugin copies.

## Daily Workflow

- **Pull updates**: Run `git pull` inside `SkillsSync`. Antigravity reads directly from the checked-out working tree.
- **Edit safely on a feature branch**:
  - **Live testing**: `git checkout -b feat/<name>`, edit, test in Antigravity, then merge into `main`. Switch back to `main` to roll back immediately.
  - **Isolated editing**: Keep this clone on `main` and use `git worktree add ../SkillsSync-dev -b feat/<name>` for larger refactors.
