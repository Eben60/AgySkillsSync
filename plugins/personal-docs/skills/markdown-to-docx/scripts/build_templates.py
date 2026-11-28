#!/usr/bin/env python3
"""Generate bundled A4 Portrait and A4 Landscape Pandoc reference templates.

Both templates are derived from Pandoc's built-in default `reference.docx` with:
  - Explicit `<w:pgSz>` and `<w:pgMar>` inside `<w:sectPr>`
  - `VerbatimChar` code font size set to 10 pt (`w:sz w:val="20"`)

Page geometry:
  - portrait-a4.docx:  A4 Portrait (210 x 297 mm), 20 mm margins (1134 twips)
  - landscape-a4.docx: A4 Landscape (297 x 210 mm), 1-inch / 25.4 mm margins (1440 twips)
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

TEMPLATES = {
    "portrait-a4.docx": {
        "pgSz": '<w:pgSz w:w="11906" w:h="16838" w:orient="portrait"/>',
        "pgMar": (
            '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
            'w:left="1134" w:header="720" w:footer="720" w:gutter="0"/>'
        ),
    },
    "landscape-a4.docx": {
        "pgSz": '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>',
        "pgMar": (
            '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
            'w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
        ),
    },
}


def patch_document_xml(xml_text: str, pg_sz: str, pg_mar: str) -> str:
    if "<w:sectPr>" not in xml_text:
        raise ValueError("Expected <w:sectPr> in Pandoc default word/document.xml")
    patched = xml_text.replace("<w:sectPr>", f"<w:sectPr>{pg_sz}{pg_mar}", 1)
    ET.fromstring(patched.encode("utf-8"))
    return patched


def patch_styles_xml(xml_text: str, code_half_pts: int = 20) -> str:
    pattern = re.compile(
        r'(<w:style\b[^>]*w:styleId="VerbatimChar"[^>]*>.*?</w:style>)',
        re.DOTALL,
    )
    match = pattern.search(xml_text)
    if not match:
        raise ValueError('Expected styleId="VerbatimChar" in Pandoc default word/styles.xml')

    block = match.group(1)
    if re.search(r'<w:sz\b[^>]*/>', block):
        block = re.sub(
            r'<w:sz\b[^>]*/>',
            f'<w:sz w:val="{code_half_pts}" /><w:szCs w:val="{code_half_pts}" />',
            block,
            count=1,
        )
    else:
        block = block.replace(
            "</w:rPr>",
            f'<w:sz w:val="{code_half_pts}" /><w:szCs w:val="{code_half_pts}" /></w:rPr>',
            1,
        )

    patched = xml_text[: match.start()] + block + xml_text[match.end() :]
    ET.fromstring(patched.encode("utf-8"))
    return patched


def build_templates(out_dir: Path, code_pt: float = 10.0) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    code_half_pts = int(round(code_pt * 2))

    raw_ref = subprocess.check_output(
        ["pandoc", "--print-default-data-file", "reference.docx"]
    )

    with zipfile.ZipFile(io.BytesIO(raw_ref), "r") as zin:
        base_files = {item.filename: zin.read(item.filename) for item in zin.infolist()}

    base_doc_xml = base_files["word/document.xml"].decode("utf-8")
    base_styles_xml = base_files["word/styles.xml"].decode("utf-8")
    patched_styles_xml = patch_styles_xml(base_styles_xml, code_half_pts=code_half_pts)

    for filename, spec in TEMPLATES.items():
        files = dict(base_files)
        files["word/document.xml"] = patch_document_xml(
            base_doc_xml, spec["pgSz"], spec["pgMar"]
        ).encode("utf-8")
        files["word/styles.xml"] = patched_styles_xml.encode("utf-8")

        dest = out_dir / filename
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for name, data in files.items():
                zout.writestr(name, data)
        print(f"Wrote {dest} ({dest.stat().st_size} bytes)")


def main() -> int:
    default_out = Path(__file__).resolve().parent.parent / "resources"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=default_out,
        help=f"Output directory for templates (default: {default_out})",
    )
    parser.add_argument(
        "--code-pt",
        type=float,
        default=10.0,
        help="Code font size in points for VerbatimChar (default: 10.0)",
    )
    args = parser.parse_args()
    build_templates(args.out_dir, code_pt=args.code_pt)
    return 0


if __name__ == "__main__":
    sys.exit(main())
