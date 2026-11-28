---
name: markdown-to-docx
description: >-
  Convert Markdown documents (with LaTeX math, tables, code blocks, and embedded images)
  into formatted MS Word (.docx) files via Pandoc. Automatically selects A4 Landscape
  when wide tables or wide code blocks are present, audits the generated OpenXML structure
  and image bounds, and supports optional visual verification with LibreOffice.
---

# Markdown to DOCX Conversion

Convert Markdown documents into MS Word (`.docx`) files via Pandoc using bundled A4 reference templates (10 pt Consolas code font), automated OpenXML verification, and optional LibreOffice visual previews.

---

## Layout Selection Rules

Apply these rules in order:

1. **Explicit user request wins**: Follow any user-specified `--layout portrait`, `--layout landscape`, mixed-section request, or custom `--reference-doc`.
2. **Existing mixed-layout OpenXML**: If the Markdown already contains raw `{=openxml}` `<w:sectPr>` blocks, use `portrait-a4.docx` as the base template so the final section stays A4 Portrait.
3. **Automatic A4 Landscape (no prompt required)**: Convert the whole document to **A4 Landscape** (`landscape-a4.docx`) without asking when any of these appear:
   - A Markdown table with **5 or more columns**.
   - A **4-column** Markdown table whose longest printable row exceeds **85 characters**.
   - Any fenced code block (excluding raw `{=...}` blocks) with a line longer than **85 characters** (the safe single-line fit for 10 pt Consolas on A4 Portrait with 20 mm margins).
4. **Default**: Otherwise, convert to **A4 Portrait** (`portrait-a4.docx`, 20 mm margins).

Leave the source `.md` file untouched during standard conversions. Only edit the Markdown (or add OpenXML blocks) when the user explicitly requests mixed orientations, page breaks, or column/image adjustments.

---

## Standard Conversion Workflow

Resolve `<skill_dir>` to the directory containing this `SKILL.md` (use `python3` on macOS/Linux or `python` on Windows).

1. **Run [md_to_docx.py](./scripts/md_to_docx.py)**:
   ```bash
   # Auto-detect layout (A4 Portrait vs. A4 Landscape) and write <stem>.docx alongside source
   python3 <skill_dir>/scripts/md_to_docx.py path/to/report.md

   # Force layout or set explicit output path
   python3 <skill_dir>/scripts/md_to_docx.py path/to/report.md --layout landscape -o path/to/out.docx

   # Use a project-specific reference template
   python3 <skill_dir>/scripts/md_to_docx.py path/to/report.md --reference-doc path/to/template.docx
   ```

   `md_to_docx.py` performs four steps automatically:
   - Checks for an active Microsoft Word lock file (`~$...docx`) in the output directory and warns if found.
   - Runs `pandoc` from the Markdown file's directory with `-f markdown+tex_math_dollars` so relative image links and `$...$` / `$$...$$` math resolve cleanly.
   - Surfaces all Pandoc stderr warnings (such as unconvertible TeX math).
   - Audits `word/document.xml` in the output `.docx`, reporting file size, section orientations, table column counts, native Word OMML equation count (`<m:oMath>`), and embedded image dimensions (flagging any image that overflows printable page height or width without silently resizing it).

2. **Review the audit output and report to the user**:
   - Report the clickable link to the generated `.docx`, the chosen layout (and reason if auto-selected), and the XML audit summary.
   - If Pandoc warns about TeX syntax or the audit flags an image height overflow (for example, a near-square plot exceeding ~6.2 in height on A4 Landscape), report the exact warning and suggest a targeted fix (such as `{height=5.5in}`).

---

## Optional Visual Verification (LibreOffice + Ghostscript)

Skip visual rendering for routine conversions that pass the XML audit cleanly. Run [render_preview.py](./scripts/render_preview.py) when:
- The document uses mixed portrait/landscape sections or custom OpenXML breaks.
- The XML audit flags image overflow, TeX warnings, or very dense tables.
- The user asks for visual verification.

```bash
# Render DOCX pages to PNGs in the conversation scratch directory (or ./tmp/)
python3 <skill_dir>/scripts/render_preview.py path/to/report.docx <scratch_dir>/docx_preview
```

- Automatically locates LibreOffice (`soffice` / `libreoffice` / `soffice.exe`, with an isolated temporary user profile inside the preview directory) and Ghostscript (`gs` / `gswin64c`) across macOS, Linux, and Windows to write `page-01.png`, `page-02.png`, etc.
- Always write previews to the conversation scratch directory (or `./tmp/`), never into the user's document folder.
- Inspect rendered PNGs with `read_file` to verify pagination, table wrapping, and equation rendering.
- Runs inside the standard sandbox (`BypassSandbox: false`) with no elevation required.

---

## Advanced Layouts & Template Maintenance

Read [advanced-layout.md](./references/advanced-layout.md) when you need:
- Mixed Portrait and Landscape sections using raw `{=openxml}` `<w:sectPr>` blocks.
- Explicit page breaks and `<w:keepNext/>` rules.
- Pipe-table separator dash tuning to balance Pandoc `gridCol` column widths.
- Constraining tall images on Landscape pages (`{height=5.5in}`).
- Rebuilding or customizing the bundled reference templates via [build_templates.py](./scripts/build_templates.py).

---

## Files & Resources

- [md_to_docx.py](./scripts/md_to_docx.py) — Conversion wrapper with wide-element detection and OpenXML audit.
- [render_preview.py](./scripts/render_preview.py) — Cross-platform LibreOffice + Ghostscript page-to-PNG preview helper.
- [build_templates.py](./scripts/build_templates.py) — Generator for the bundled A4 Portrait and A4 Landscape `.docx` templates.
- [portrait-a4.docx](./resources/portrait-a4.docx) — A4 Portrait reference template (`11906 × 16838` twips, 20 mm margins, 10 pt Consolas code font).
- [landscape-a4.docx](./resources/landscape-a4.docx) — A4 Landscape reference template (`16838 × 11906` twips, 25.4 mm / 1-inch margins, 10 pt Consolas code font).
- [advanced-layout.md](./references/advanced-layout.md) — Recipes for mixed orientations, page breaks, column tuning, and image sizing.
