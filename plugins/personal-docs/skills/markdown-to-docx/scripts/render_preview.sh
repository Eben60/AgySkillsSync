#!/usr/bin/env zsh
# Render a DOCX file to per-page PNG images using LibreOffice + Ghostscript.
# Usage: zsh render_preview.sh <input.docx> [output_dir] [dpi]

set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: zsh render_preview.sh <input.docx> [output_dir] [dpi]" >&2
  exit 1
fi

INPUT_DOCX="${1:A}"
OUT_DIR="${2:-./tmp/docx_preview}"
DPI="${3:-150}"

if [[ ! -f "${INPUT_DOCX}" ]]; then
  echo "Error: DOCX file not found: ${INPUT_DOCX}" >&2
  exit 1
fi

mkdir -p "${OUT_DIR}"
OUT_DIR="${OUT_DIR:A}"
PROFILE_DIR="${OUT_DIR}/_lo_profile"
mkdir -p "${PROFILE_DIR}"

SOFFICE=""
if [[ -x "/Applications/LibreOffice.app/Contents/MacOS/soffice" ]]; then
  SOFFICE="/Applications/LibreOffice.app/Contents/MacOS/soffice"
elif command -v soffice >/dev/null 2>&1; then
  SOFFICE="$(command -v soffice)"
else
  echo "Error: LibreOffice (soffice) not found in /Applications/LibreOffice.app or PATH." >&2
  exit 1
fi

if ! command -v gs >/dev/null 2>&1; then
  echo "Error: Ghostscript (gs) not found on PATH." >&2
  exit 1
fi

STEM="${INPUT_DOCX:t:r}"
PDF_PATH="${OUT_DIR}/${STEM}.pdf"

"${SOFFICE}" \
  -env:UserInstallation="file://${PROFILE_DIR}" \
  --headless \
  --norestore \
  --nolockcheck \
  --convert-to pdf \
  --outdir "${OUT_DIR}" \
  "${INPUT_DOCX}"

if [[ ! -f "${PDF_PATH}" ]]; then
  echo "Error: LibreOffice did not produce expected PDF: ${PDF_PATH}" >&2
  exit 1
fi

gs -q -dNOPAUSE -dBATCH \
  -sDEVICE=png16m \
  -r"${DPI}" \
  -sOutputFile="${OUT_DIR}/page-%02d.png" \
  "${PDF_PATH}"

echo "Rendered PNG pages:"
ls -1 "${OUT_DIR}"/page-*.png
