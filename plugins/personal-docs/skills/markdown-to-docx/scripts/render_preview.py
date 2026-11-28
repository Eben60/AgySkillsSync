#!/usr/bin/env python3
"""Render a DOCX file to per-page PNG images using LibreOffice and Ghostscript."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


def find_soffice() -> str | None:
    """Locate the LibreOffice soffice executable across macOS, Linux, and Windows."""
    mac_bundle = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    if mac_bundle.is_file() and os.access(mac_bundle, os.X_OK):
        return str(mac_bundle)

    for candidate in ("soffice", "libreoffice", "soffice.exe"):
        found = shutil.which(candidate)
        if found:
            return found

    if sys.platform == "win32":
        for root in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
        ):
            win_exe = root / "LibreOffice" / "program" / "soffice.exe"
            if win_exe.is_file():
                return str(win_exe)

    return None


def find_ghostscript() -> str | None:
    """Locate the Ghostscript executable across macOS, Linux, and Windows."""
    for candidate in ("gs", "gswin64c", "gswin32c"):
        found = shutil.which(candidate)
        if found:
            return found

    for mac_path in (Path("/opt/homebrew/bin/gs"), Path("/usr/local/bin/gs")):
        if mac_path.is_file() and os.access(mac_path, os.X_OK):
            return str(mac_path)

    if sys.platform == "win32":
        for root in (
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
        ):
            gs_root = root / "gs"
            if gs_root.is_dir():
                matches = sorted(gs_root.glob("gs*/bin/gswin*c.exe"), reverse=True)
                if matches:
                    return str(matches[0])

    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render a DOCX file to per-page PNG images via LibreOffice + Ghostscript."
    )
    parser.add_argument("input_docx", type=Path, help="Path to the input .docx file.")
    parser.add_argument(
        "output_dir",
        nargs="?",
        type=Path,
        default=Path("./tmp/docx_preview"),
        help="Directory for rendered PDF and PNG pages (default: ./tmp/docx_preview).",
    )
    parser.add_argument(
        "dpi",
        nargs="?",
        type=int,
        default=150,
        help="Output PNG resolution in DPI (default: 150).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_docx = args.input_docx.resolve()
    if not input_docx.is_file():
        print(f"Error: DOCX file not found: {input_docx}", file=sys.stderr)
        return 1

    soffice = find_soffice()
    if not soffice:
        print(
            "Error: LibreOffice (soffice) not found in standard locations or PATH.",
            file=sys.stderr,
        )
        return 1

    gs = find_ghostscript()
    if not gs:
        print(
            "Error: Ghostscript (gs / gswin64c) not found in standard locations or PATH.",
            file=sys.stderr,
        )
        return 1

    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    profile_dir = out_dir / "_lo_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)

    pdf_path = out_dir / f"{input_docx.stem}.pdf"

    lo_cmd = [
        soffice,
        f"-env:UserInstallation={profile_dir.as_uri()}",
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--convert-to",
        "pdf",
        "--outdir",
        str(out_dir),
        str(input_docx),
    ]
    lo_proc = subprocess.run(lo_cmd, capture_output=True, text=True)
    if lo_proc.returncode != 0:
        if lo_proc.stderr.strip():
            print(lo_proc.stderr.strip(), file=sys.stderr)
        print(f"Error: LibreOffice exited with status {lo_proc.returncode}", file=sys.stderr)
        return lo_proc.returncode

    if not pdf_path.is_file():
        print(f"Error: LibreOffice did not produce expected PDF: {pdf_path}", file=sys.stderr)
        return 1

    gs_cmd = [
        gs,
        "-q",
        "-dNOPAUSE",
        "-dBATCH",
        "-sDEVICE=png16m",
        f"-r{args.dpi}",
        f"-sOutputFile={out_dir / 'page-%02d.png'}",
        str(pdf_path),
    ]
    gs_proc = subprocess.run(gs_cmd, capture_output=True, text=True)
    if gs_proc.returncode != 0:
        if gs_proc.stderr.strip():
            print(gs_proc.stderr.strip(), file=sys.stderr)
        print(f"Error: Ghostscript exited with status {gs_proc.returncode}", file=sys.stderr)
        return gs_proc.returncode

    pngs = sorted(out_dir.glob("page-*.png"))
    print("Rendered PNG pages:")
    for png in pngs:
        print(png)
    return 0


if __name__ == "__main__":
    sys.exit(main())
