#!/usr/bin/env python3
"""Convert a Markdown file to MS Word (.docx) via Pandoc with layout auto-detection and OpenXML audit."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"

TWIPS_PER_INCH = 1440.0
MM_PER_INCH = 25.4
EMU_PER_INCH = 914400.0

SKILL_DIR = Path(__file__).resolve().parent.parent
RESOURCES_DIR = SKILL_DIR / "resources"
PORTRAIT_REF = RESOURCES_DIR / "portrait-a4.docx"
LANDSCAPE_REF = RESOURCES_DIR / "landscape-a4.docx"

TABLE_SEP_RE = re.compile(
    r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$"
)
FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
RAW_BLOCK_RE = re.compile(r"^\s*\{=[a-zA-Z0-9_-]+")


@dataclass
class MarkdownAnalysis:
    has_mixed_openxml: bool = False
    tables: list[tuple[int, int, int]] = field(default_factory=list)  # (line_no, ncols, max_row_len)
    wide_reasons: list[str] = field(default_factory=list)
    max_code_line_len: int = 0
    max_code_line_no: int = 0


def split_table_cells(line: str) -> list[str]:
    """Split a Markdown pipe-table row into trimmed cells, respecting escaped pipes."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith(r"\|"):
        s = s[:-1]
    cells = re.split(r"(?<!\\)\|", s)
    return [c.strip() for c in cells]


def approx_printable_text(cell: str) -> str:
    """Estimate visible text length of a Markdown table cell (strip link URLs and markup)."""
    s = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cell)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\\text\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\[a-zA-Z]+", "x", s)
    s = re.sub(r"[`*$~_{}]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def analyze_markdown(
    text: str,
    code_threshold: int = 85,
    table_row_threshold: int = 85,
) -> MarkdownAnalysis:
    analysis = MarkdownAnalysis()
    lines = text.splitlines()

    in_fence = False
    fence_char = ""
    fence_len = 0
    in_raw_block = False
    in_openxml_block = False

    n = len(lines)
    i = 0
    while i < n:
        line = lines[i]
        line_no = i + 1

        if in_fence:
            close_match = re.match(rf"^\s*{re.escape(fence_char)}{{{fence_len},}}\s*$", line)
            if close_match:
                in_fence = False
                in_raw_block = False
                in_openxml_block = False
            else:
                if in_openxml_block and "<w:sectPr" in line:
                    analysis.has_mixed_openxml = True
                elif not in_raw_block:
                    expanded = line.expandtabs(4)
                    if len(expanded) > analysis.max_code_line_len:
                        analysis.max_code_line_len = len(expanded)
                        analysis.max_code_line_no = line_no
            i += 1
            continue

        open_match = FENCE_OPEN_RE.match(line)
        if open_match:
            fence_str = open_match.group(1)
            info = open_match.group(2).strip()
            in_fence = True
            fence_char = fence_str[0]
            fence_len = len(fence_str)
            in_raw_block = bool(RAW_BLOCK_RE.match(info))
            in_openxml_block = info.startswith("{=openxml")
            i += 1
            continue

        # Detect pipe tables: header row + separator row
        if (
            i + 1 < n
            and "|" in line
            and TABLE_SEP_RE.match(lines[i + 1])
        ):
            header_cells = split_table_cells(line)
            sep_cells = split_table_cells(lines[i + 1])
            if len(header_cells) == len(sep_cells) and len(header_cells) >= 2:
                ncols = len(header_cells)
                start_line = line_no
                max_row_len = sum(len(approx_printable_text(c)) for c in header_cells) + (ncols - 1) * 3
                j = i + 2
                while j < n and "|" in lines[j] and lines[j].strip():
                    row_cells = split_table_cells(lines[j])
                    row_len = sum(len(approx_printable_text(c)) for c in row_cells) + max(0, len(row_cells) - 1) * 3
                    if row_len > max_row_len:
                        max_row_len = row_len
                    j += 1
                analysis.tables.append((start_line, ncols, max_row_len))
                if ncols >= 5:
                    analysis.wide_reasons.append(f"table at line {start_line} has {ncols} columns")
                elif ncols == 4 and max_row_len > table_row_threshold:
                    analysis.wide_reasons.append(
                        f"4-column table at line {start_line} has wide row (~{max_row_len} chars > {table_row_threshold})"
                    )
                i = j
                continue

        i += 1

    if analysis.max_code_line_len > code_threshold:
        analysis.wide_reasons.append(
            f"code block line {analysis.max_code_line_no} is {analysis.max_code_line_len} chars (> {code_threshold})"
        )

    return analysis


def find_word_lock_files(output_docx: Path) -> list[Path]:
    """Detect Microsoft Word lock files (e.g. ~$report.docx or ~$port.docx)."""
    parent = output_docx.parent
    if not parent.exists():
        return []
    name = output_docx.name
    candidates = {f"~${name}"}
    if len(name) > 2:
        candidates.add(f"~${name[2:]}")
    return [parent / c for c in sorted(candidates) if (parent / c).exists()]


def parse_sect_info(sp: ET.Element) -> dict:
    pg_sz = sp.find(f"{{{W_NS}}}pgSz")
    pg_mar = sp.find(f"{{{W_NS}}}pgMar")

    w_tw = int(pg_sz.attrib.get(f"{{{W_NS}}}w", 11906)) if pg_sz is not None else 11906
    h_tw = int(pg_sz.attrib.get(f"{{{W_NS}}}h", 16838)) if pg_sz is not None else 16838
    orient = (
        pg_sz.attrib.get(f"{{{W_NS}}}orient")
        if pg_sz is not None and f"{{{W_NS}}}orient" in pg_sz.attrib
        else ("landscape" if w_tw > h_tw else "portrait")
    )

    top_tw = int(pg_mar.attrib.get(f"{{{W_NS}}}top", 1440)) if pg_mar is not None else 1440
    bot_tw = int(pg_mar.attrib.get(f"{{{W_NS}}}bottom", 1440)) if pg_mar is not None else 1440
    left_tw = int(pg_mar.attrib.get(f"{{{W_NS}}}left", 1440)) if pg_mar is not None else 1440
    right_tw = int(pg_mar.attrib.get(f"{{{W_NS}}}right", 1440)) if pg_mar is not None else 1440

    printable_w_in = (w_tw - left_tw - right_tw) / TWIPS_PER_INCH
    printable_h_in = (h_tw - top_tw - bot_tw) / TWIPS_PER_INCH

    return {
        "orient": orient,
        "w_mm": (w_tw / TWIPS_PER_INCH) * MM_PER_INCH,
        "h_mm": (h_tw / TWIPS_PER_INCH) * MM_PER_INCH,
        "margins_mm": tuple(
            round((m / TWIPS_PER_INCH) * MM_PER_INCH, 1)
            for m in (top_tw, right_tw, bot_tw, left_tw)
        ),
        "printable_w_in": printable_w_in,
        "printable_h_in": printable_h_in,
    }


def audit_docx(docx_path: Path) -> list[str]:
    """Audit generated DOCX OpenXML structure and return warning strings."""
    warnings: list[str] = []
    size_bytes = docx_path.stat().st_size
    size_str = (
        f"{size_bytes / (1024 * 1024):.2f} MB"
        if size_bytes >= 1024 * 1024
        else f"{size_bytes / 1024:.1f} KB"
    )

    with zipfile.ZipFile(docx_path, "r") as z:
        doc_root = ET.fromstring(z.read("word/document.xml"))
        styles_root = ET.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in z.namelist() else None

    body = doc_root.find(f"{{{W_NS}}}body")
    if body is None:
        raise ValueError("Missing <w:body> in word/document.xml")

    # Walk top-level body children to associate images with their owning section.
    # In OOXML, a section's <w:sectPr> appears at the END of that section (inside the last
    # paragraph's <w:pPr>) or as the final direct child of <w:body>.
    sections: list[dict] = []
    pending_images: list[tuple[float, float]] = []
    section_images: list[tuple[int, float, float]] = []

    for child in list(body):
        tag = child.tag
        for ext in child.findall(f".//{{{WP_NS}}}extent"):
            cx = int(ext.attrib.get("cx", 0)) / EMU_PER_INCH
            cy = int(ext.attrib.get("cy", 0)) / EMU_PER_INCH
            pending_images.append((cx, cy))

        sect_pr = None
        if tag == f"{{{W_NS}}}sectPr":
            sect_pr = child
        elif tag == f"{{{W_NS}}}p":
            p_pr = child.find(f"{{{W_NS}}}pPr")
            if p_pr is not None:
                sect_pr = p_pr.find(f"{{{W_NS}}}sectPr")

        if sect_pr is not None:
            sec_idx = len(sections)
            sections.append(parse_sect_info(sect_pr))
            for cx, cy in pending_images:
                section_images.append((sec_idx, cx, cy))
            pending_images = []

    if pending_images:
        sec_idx = max(0, len(sections) - 1)
        for cx, cy in pending_images:
            section_images.append((sec_idx, cx, cy))

    tables = body.findall(f".//{{{W_NS}}}tbl")
    table_cols = [len(tbl.findall(f".//{{{W_NS}}}gridCol")) for tbl in tables]
    omml_count = len(body.findall(f".//{{{M_NS}}}oMath"))

    # Check VerbatimChar font size in styles.xml
    code_pt_str = "unknown"
    if styles_root is not None:
        for st in styles_root.findall(f"{{{W_NS}}}style"):
            if st.attrib.get(f"{{{W_NS}}}styleId") == "VerbatimChar":
                sz = st.find(f".//{{{W_NS}}}sz")
                if sz is not None and f"{{{W_NS}}}val" in sz.attrib:
                    code_pt_str = f"{int(sz.attrib[f'{{{W_NS}}}val']) / 2:g} pt"

    print(f"\n=== DOCX Audit: {docx_path} ({size_str}) ===")
    print(f"Sections ({len(sections)}):")
    for idx, s in enumerate(sections, 1):
        t, r, b, l = s["margins_mm"]
        print(
            f"  - Section {idx}: {s['orient']} ({s['w_mm']:.0f} x {s['h_mm']:.0f} mm, "
            f"margins T/R/B/L={t}/{r}/{b}/{l} mm, printable {s['printable_w_in']:.2f} x {s['printable_h_in']:.2f} in)"
        )
    print(f"Code font (VerbatimChar): {code_pt_str}")
    print(f"Tables: {len(tables)}" + (f" (columns: {table_cols})" if tables else ""))
    print(f"Native OMML equations (<m:oMath>): {omml_count}")
    print(f"Embedded images: {len(section_images)}")

    for img_idx, (sec_idx, cx, cy) in enumerate(section_images, 1):
        sec = sections[sec_idx] if sec_idx < len(sections) else sections[-1]
        status = "OK"
        if cy > sec["printable_h_in"] + 0.05:
            status = (
                f"OVERFLOW HEIGHT ({cy:.2f} in > printable {sec['printable_h_in']:.2f} in "
                f"in Section {sec_idx + 1} {sec['orient']})"
            )
            warnings.append(f"Image {img_idx}: {status}")
        elif cx > sec["printable_w_in"] + 0.05:
            status = (
                f"OVERFLOW WIDTH ({cx:.2f} in > printable {sec['printable_w_in']:.2f} in "
                f"in Section {sec_idx + 1} {sec['orient']})"
            )
            warnings.append(f"Image {img_idx}: {status}")
        print(f"  - Image {img_idx} (Sec {sec_idx + 1}): {cx:.2f} in x {cy:.2f} in [{status}]")

    if warnings:
        print("\nAudit Warnings:")
        for w in warnings:
            print(f"  [WARNING] {w}")

    return warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Input Markdown file (or .docx with --audit-only)")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output .docx path (default: <stem>.docx alongside input)")
    parser.add_argument(
        "--layout",
        choices=("auto", "portrait", "landscape"),
        default="auto",
        help="Page layout selection (default: auto)",
    )
    parser.add_argument(
        "--reference-doc",
        type=Path,
        default=None,
        help="Custom Pandoc reference .docx (overrides --layout template selection)",
    )
    parser.add_argument(
        "--code-threshold",
        type=int,
        default=85,
        help="Code block line length threshold for auto-landscape (default: 85)",
    )
    parser.add_argument(
        "--table-row-threshold",
        type=int,
        default=85,
        help="4-column table printable row width threshold for auto-landscape (default: 85)",
    )
    parser.add_argument(
        "--from-format",
        default="markdown+tex_math_dollars",
        help="Pandoc input format (default: markdown+tex_math_dollars)",
    )
    parser.add_argument("--toc", action="store_true", help="Include table of contents")
    parser.add_argument("--number-sections", action="store_true", help="Number sections")
    parser.add_argument(
        "--extra-pandoc-arg",
        action="append",
        default=[],
        help="Additional argument passed to pandoc (repeatable)",
    )
    parser.add_argument(
        "--audit-only",
        action="store_true",
        help="Skip conversion and audit an existing .docx file",
    )
    args = parser.parse_args()

    input_path = args.input.resolve()
    if not input_path.exists():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        return 1

    if args.audit_only:
        audit_docx(input_path)
        return 0

    output_path = (args.output if args.output else input_path.with_suffix(".docx")).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    lock_files = find_word_lock_files(output_path)
    if lock_files:
        print(
            f"[WARNING] Word lock file detected ({', '.join(p.name for p in lock_files)}). "
            "If the document is open in Microsoft Word, close and reopen it after conversion.",
            file=sys.stderr,
        )

    md_text = input_path.read_text(encoding="utf-8")
    analysis = analyze_markdown(
        md_text,
        code_threshold=args.code_threshold,
        table_row_threshold=args.table_row_threshold,
    )

    if args.reference_doc is not None:
        ref_doc = args.reference_doc.resolve()
        if not ref_doc.exists():
            print(f"Error: reference doc not found: {ref_doc}", file=sys.stderr)
            return 1
        chosen_desc = f"custom ({ref_doc.name})"
        reason = "explicit --reference-doc"
    elif args.layout == "portrait":
        ref_doc = PORTRAIT_REF
        chosen_desc = "portrait-a4"
        reason = "explicit --layout portrait"
    elif args.layout == "landscape":
        ref_doc = LANDSCAPE_REF
        chosen_desc = "landscape-a4"
        reason = "explicit --layout landscape"
    else:
        if analysis.has_mixed_openxml:
            ref_doc = PORTRAIT_REF
            chosen_desc = "portrait-a4 (mixed OpenXML preserved)"
            reason = "existing raw OpenXML <w:sectPr> blocks detected"
        elif analysis.wide_reasons:
            ref_doc = LANDSCAPE_REF
            chosen_desc = "landscape-a4"
            reason = "; ".join(analysis.wide_reasons)
        else:
            ref_doc = PORTRAIT_REF
            chosen_desc = "portrait-a4"
            reason = "no wide tables or wide code blocks detected"

    if not ref_doc.exists():
        print(
            f"Error: bundled template missing: {ref_doc}\n"
            f"Rebuild with: python3 {SKILL_DIR / 'scripts' / 'build_templates.py'}",
            file=sys.stderr,
        )
        return 1

    print(f"Layout: {chosen_desc} ({reason})")
    print(f"Template: {ref_doc}")

    cmd = [
        "pandoc",
        str(input_path),
        "-f",
        args.from_format,
        "-t",
        "docx",
        f"--reference-doc={ref_doc}",
        "-o",
        str(output_path),
    ]
    if args.toc:
        cmd.append("--toc")
    if args.number_sections:
        cmd.append("--number-sections")
    cmd.extend(args.extra_pandoc_arg)

    proc = subprocess.run(
        cmd,
        cwd=str(input_path.parent),
        capture_output=True,
        text=True,
    )
    if proc.stderr.strip():
        print("\n=== Pandoc Warnings / Messages ===", file=sys.stderr)
        print(proc.stderr.strip(), file=sys.stderr)
    if proc.returncode != 0:
        print(f"Error: pandoc exited with status {proc.returncode}", file=sys.stderr)
        return proc.returncode

    audit_docx(output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
