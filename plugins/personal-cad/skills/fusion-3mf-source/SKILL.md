---
name: fusion-3mf-source
description: >-
  Trace exported 3MF files back to their exact source Autodesk Fusion (Fusion 360)
  cloud folder, design name, version number, and component/body across macOS and
  Windows 11. Use when the user wants to identify which Fusion design or assembly
  version produced one or more 3MF (or related CAD/slicer) exports, even after
  Fusion session logs have rotated out.
---

# Identify Autodesk Fusion Source of 3MF Files

Trace exported `.3mf` files back to their source Fusion cloud folder, design name, version number, and exported body/component by correlating `.3mf` internal metadata, UTC timestamps, Fusion's local cloud browser cache, milestone cache, local design cache, and session logs.

Resolve `<skill_dir>` to the directory containing this `SKILL.md` (use `python3` on macOS/Linux or `python` on Windows 11).

---

## Platform Differences (macOS vs. Windows 11)

| Aspect | macOS | Windows 11 |
| :--- | :--- | :--- |
| **Fusion user data root** | `~/Library/Application Support/Autodesk/Autodesk Fusion 360/<USER_ID>/` | `%LOCALAPPDATA%\Autodesk\Autodesk Fusion 360\<USER_ID>\` |
| **Python command** | `python3` | `python` (or `py -3`) |
| **Creation timestamp** | `st_birthtime` | `st_birthtime` / `st_ctime` |
| **Machine-local artifacts** | `logs/AppLogFile*.log`, `W.login/F/`, `MRU.xml` | Same (only reflects sessions on that PC) |
| **Cross-machine cloud cache** | `NsCloudBrowserCache_<hub>.dat` | Same — mirrors cloud hub folders, version timestamps, and thumbnails across both machines once synced |

**Working on both macOS and Windows 11:**
- If an export happened on your *other* computer, `logs/AppLogFile*.log` and `W.login/F/` on the current machine will not contain that session.
- `NsCloudBrowserCache_<hub>.dat` still frequently has the answer because Fusion caches cloud folder listings, version UTC timestamps, and historical version thumbnails from Autodesk's cloud hub on every machine where that hub/folder has been browsed.
- Always compare timestamps in **UTC** (Fusion's cache stores `+0000` UTC timestamps, while local filesystems display local time).

---

## Investigation Workflow

> **Sandbox note:** Accessing Fusion's application support directory (`~/Library/Application Support/Autodesk/...` or `%LOCALAPPDATA%\Autodesk\...`) and external export folders typically requires `BypassSandbox: true` when sandboxed access is denied. Follow standard sandbox rules (try sandboxed first, then elevate only the command that needs it).

### 1. Inspect the Exported `.3mf` File(s)

Run [find_fusion_source.py](./scripts/find_fusion_source.py) `inspect-3mf` on the target `.3mf` file(s) or folder, extracting thumbnails to the conversation scratch directory (`<scratch_dir>/fusion_verify` or `./tmp/fusion_verify`):

```bash
python3 <skill_dir>/scripts/find_fusion_source.py inspect-3mf \
  path/to/export1.3mf path/to/export2.3mf \
  --thumbnails-dir <scratch_dir>/fusion_verify
```

Record for each file:
- **Exact local and UTC timestamps** (watch for sibling unprefixed/earlier `.3mf` files in the same folder — a slicer-saved `.3mf` often sits minutes after the raw Fusion `.3mf` export).
- **Direct Fusion export vs. slicer `.3mf`**:
  - Direct Fusion export: `3D/3dmodel.model` + `Metadata/thumbnail.png`, `<metadata name="Title">` = exported component/design name, `<object name="...">` = body/component name(s).
  - Slicer `.3mf` (Bambu Studio / OrcaSlicer / PrusaSlicer): contains `Metadata/model_settings.config`, `Metadata/plate_*.png`, or `Metadata/slice_info.config` — check `model_settings.config` for preserved original object/source names.

### 2. Locate Fusion Local Data and Check Log Coverage

```bash
python3 <skill_dir>/scripts/find_fusion_source.py locate-fusion
```

This discovers all `<USER_ID>` directories on macOS or Windows 11 and reports:
- Available `NsCloudBrowserCache_*.dat` hub caches (highest historical value).
- `logs/AppLogFile*.log` date coverage — Fusion creates one `AppLogFile` per launch and purges by rolling session count, so exports more than a few sessions old are often absent from `logs/`.
- `W.login/MilestoneCacheData.dat`, `MRU.xml` (UTF-16 encoded), and `W.login/F/` cached `.f3d` count.

### 3. Search Fusion Caches and Extract Version Thumbnails

Search around the `.3mf` UTC date(s) and any component/body names from Step 1:

```bash
# Search by export date window (±1 day covers UTC midnight rollover) and keywords
python3 <skill_dir>/scripts/find_fusion_source.py search-cache \
  --date YYYY-MM-DD \
  --window-days 1 \
  --query ComponentName BodyName \
  --extract-thumbnails <scratch_dir>/fusion_verify

# Optional: also scan locally cached .f3d archives and session logs
python3 <skill_dir>/scripts/find_fusion_source.py search-cache \
  --date YYYY-MM-DD \
  --query ComponentName \
  --search-f3d \
  --search-logs
```

Once candidate lineage IDs appear, dump their full version timelines and extract every cached version thumbnail:

```bash
python3 <skill_dir>/scripts/find_fusion_source.py search-cache \
  --lineage <22-char-lineage-id> \
  --extract-thumbnails <scratch_dir>/fusion_verify
```

### 4. Correlate Timeline and Visually Verify Thumbnails

1. **Match UTC save timestamps to UTC export timestamps**: A Fusion cloud save (`vN`) seconds to minutes before a `.3mf` export (or tightly bracketing a batch of exports) is a strong primary link.
2. **Inspect thumbnails side-by-side with `read_file`**: Compare `export_<file>.png` against `fusion_<design>_v<N>.png` in `<scratch_dir>/fusion_verify`.
   - **Critical pitfall**: A design's *latest* version thumbnail in Fusion's Data Panel can look completely different from the exported historical version if the geometry was later revised. Always inspect the historical version thumbnail (`vN`), not only the latest version.
3. **Watch for multi-design batches**: Parts exported in the same evening may come from separate Fusion designs in the same cloud folder rather than a single assembly. Verify each export's timestamp and thumbnail independently.

---

## Reporting Checklist

Report these fields clearly so the user can open the exact file in Fusion's Data Panel:
- **Hub / Cloud folder path** (e.g., `Project / Subfolder`)
- **Design name** and **lineage URN**
- **Exact version number (`vN`)** (or candidate version range if intermediate versions were not cached locally)
- **Exported component / body name** (`Title` and `<object name="...">` from the `.3mf`)
- **Timeline table** aligning UTC/local Fusion save times with `.3mf` export timestamps
- **Evidence source** (which cache/log files and thumbnails confirmed the match, and which machine's data was checked)

---

## Fallback Clues (Other Export Formats & Cloud Exports)

- **Fusion Archive (`.f3d`, `.f3z`)**: ZIP archive; inspect `Manifest.dat` or `DesignDescription.json` for the original document name and version.
- **STL (`.stl`)**: ASCII STLs begin with `solid <component_name>`; binary STLs carry an 80-byte header (not always populated by Fusion).
- **Cloud-translated exports**: If exported via the Fusion Web Client or Autodesk cloud translation, check the user's email for Autodesk's *"Your export is ready"* notification on the export date (it includes the exact design name and version).
