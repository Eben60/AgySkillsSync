# Advanced DOCX Layout Recipes

Use these patterns only when a document needs layout control beyond whole-document A4 Portrait or A4 Landscape.

---

## 1. Mixed Portrait and Landscape Sections

In OpenXML (`word/document.xml`), a `<w:sectPr>` inside a paragraph's `<w:pPr>` defines the page setup of the **preceding** section, and the final `<w:sectPr>` at the end of `<w:body>` (supplied by `--reference-doc`) defines the **last** section.

When inserting raw `{=openxml}` section breaks into Markdown, pass `--layout portrait` (or let `md_to_docx.py` detect `<w:sectPr>` automatically, which selects `portrait-a4.docx` so the final section stays A4 Portrait).

### Switch from Portrait (20 mm margins) to Landscape (25.4 mm margins)

Place this block immediately **before** the Landscape section (it closes the preceding Portrait section):

````markdown
```{=openxml}
<w:p>
  <w:pPr>
    <w:sectPr>
      <w:pgSz w:w="11906" w:h="16838" w:orient="portrait"/>
      <w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="720" w:footer="720" w:gutter="0"/>
    </w:sectPr>
  </w:pPr>
</w:p>
```
````

### Switch from Landscape back to Portrait

Place this block immediately **after** the Landscape section (it closes the Landscape section; subsequent content uses the next `<w:sectPr>` or `portrait-a4.docx`):

````markdown
```{=openxml}
<w:p>
  <w:pPr>
    <w:sectPr>
      <w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>
      <w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>
    </w:sectPr>
  </w:pPr>
</w:p>
```
````

---

## 2. Explicit Page Breaks & Keeping Content Together

Insert a hard page break between sections:

````markdown
```{=openxml}
<w:p><w:r><w:br w:type="page"/></w:r></w:p>
```
````

Note: Pandoc's default heading styles already keep headings attached to the following paragraph. To isolate a section (heading + short text + figure) on one dedicated page, place a page break before and/or after that section.

---

## 3. Tuning Table Column Widths

Pandoc calculates relative column widths (`<w:gridCol w:w="..."/>`) in pipe tables from the **dash counts** in the header separator row when a table is wide.

If narrow numeric columns wrap awkwardly (for example, `0.1603` wrapping onto two lines) while a label column is too narrow:
- Give the label column roughly 2× as many dashes as each uniform numeric column:

```markdown
| Flow Direction & Rate | 8 mm (bar) | 8 mm Chamfered (bar) | 10 mm (bar) | 10 mm Chamfered (bar) |
|:---------------------:|:----------:|:----------:|:----------:|:----------:|
```

Keep separator dash counts uniform across symmetric numeric columns so Pandoc assigns identical `gridCol` widths.

---

## 4. Constraining Tall Images on Landscape Pages

By default, Pandoc scales large images to the full printable width (~9.68 in on A4 Landscape). A square or tall plot (aspect ratio near 1:1) then scales to ~8–9 in tall, overflowing the ~6.27 in printable height of an A4 Landscape page.

When `md_to_docx.py` reports an `OVERFLOW HEIGHT` warning, constrain the image height in Markdown using Pandoc's image attribute syntax (preserving aspect ratio automatically):

```markdown
![Full Sector Pressure and Velocity Fields](./images/full_sector_pressure_and_velocity_fields.png){height=5.5in}
```

Recommended maximum heights:
- **A4 Landscape** (25.4 mm margins, printable height `6.27 in`): `{height=5.5in}` (leaves room for heading/caption).
- **A4 Portrait** (20 mm margins, printable height `10.12 in`): `{height=8.5in}`.

---

## 5. Regenerating or Customizing Reference Templates

Rebuild `resources/portrait-a4.docx` and `resources/landscape-a4.docx` after upgrading Pandoc (or with a different code font size):

```bash
python3 ~/.gemini/config/skills/markdown-to-docx/scripts/build_templates.py
# Or customize code font size:
python3 ~/.gemini/config/skills/markdown-to-docx/scripts/build_templates.py --code-pt 9.5
```

For project-specific corporate styles, headers, footers, or "Page X of Y" numbering, copy one of the bundled templates into the project, customize it in Microsoft Word or LibreOffice, and pass `--reference-doc path/to/custom.docx`.
