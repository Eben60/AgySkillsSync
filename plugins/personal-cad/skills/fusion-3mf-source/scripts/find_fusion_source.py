#!/usr/bin/env python3
"""Cross-platform helper for tracing exported 3MF files to their Autodesk Fusion source.

Supports macOS and Windows 11 (and explicit --fusion-dir overrides on any OS).
Uses Python standard library only.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Iterable

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

# Autodesk WIP URNs use 22-char base64url IDs (128-bit UUID without '==' padding).
URN_PREFIX_RE = rb"urn:adsk\.wip[a-z0-9]+:"
LINEAGE_ID_RE = rb"[A-Za-z0-9_-]{22}"
FOLDER_ID_RE = rb"co\.[A-Za-z0-9_-]{22}"

ISO_TS_RE = re.compile(rb"20[0-9]{2}-[0-1][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9][+-][0-9]{4}")
EPOCH_MS_RE = re.compile(rb"(?<!\d)(1[6-9][0-9]{11})(?!\d)")
APP_LOG_TS_RE = re.compile(r"AppLogFile(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})\.log$", re.IGNORECASE)


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip())
    return cleaned.strip("_") or "unnamed"


def format_timestamps(stat_res: os.stat_result) -> dict[str, str]:
    local_tz = dt.datetime.now().astimezone().tzinfo
    mtime_utc = dt.datetime.fromtimestamp(stat_res.st_mtime, tz=dt.timezone.utc)
    mtime_local = mtime_utc.astimezone(local_tz)
    info = {
        "mtime_local": mtime_local.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "mtime_utc": mtime_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    birth = getattr(stat_res, "st_birthtime", None)
    if birth is None and sys.platform == "win32":
        birth = stat_res.st_ctime
    if birth is not None:
        b_utc = dt.datetime.fromtimestamp(birth, tz=dt.timezone.utc)
        b_local = b_utc.astimezone(local_tz)
        info["created_local"] = b_local.strftime("%Y-%m-%d %H:%M:%S %Z")
        info["created_utc"] = b_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    return info


def read_len_prefixed_str(data: bytes, offset: int) -> tuple[str | None, int]:
    """Read an 8-byte little-endian length-prefixed UTF-8 string if plausible."""
    if offset < 0 or offset + 8 > len(data):
        return None, offset
    length = struct.unpack_from("<Q", data, offset)[0]
    if length == 0 or length > 4096 or offset + 8 + length > len(data):
        return None, offset
    raw = data[offset + 8 : offset + 8 + length]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, offset
    if any(ord(ch) < 0x20 and ch not in "\t\n\r" for ch in text):
        return None, offset
    return text, offset + 8 + length


def read_exact_urn(data: bytes, urn_start: int) -> tuple[str | None, int]:
    """Read exact URN using its preceding 8-byte LE length prefix when present."""
    if urn_start >= 8:
        text, end = read_len_prefixed_str(data, urn_start - 8)
        if text is not None and text.startswith("urn:adsk."):
            return text, end
    return None, urn_start


def discover_fusion_user_dirs(explicit_dir: Path | None = None) -> list[Path]:
    """Locate Autodesk Fusion user data directories (<USER_ID>) on macOS or Windows."""
    if explicit_dir is not None:
        p = explicit_dir.expanduser().resolve()
        if not p.exists():
            return []
        if is_fusion_user_dir(p):
            return [p]
        return sorted(child for child in p.iterdir() if child.is_dir() and is_fusion_user_dir(child))

    roots: list[Path] = []
    home = Path.home()
    if sys.platform == "darwin":
        base = home / "Library" / "Application Support" / "Autodesk"
        roots.extend([base / "Autodesk Fusion 360", base / "Autodesk Fusion"])
    elif sys.platform == "win32":
        local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
        base = local_app / "Autodesk"
        roots.extend([base / "Autodesk Fusion 360", base / "Autodesk Fusion"])
    else:
        # Check common locations if running under WSL or custom setups
        base = home / "Library" / "Application Support" / "Autodesk"
        roots.extend([base / "Autodesk Fusion 360", base / "Autodesk Fusion"])

    found: list[Path] = []
    seen: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if child.is_dir() and is_fusion_user_dir(child):
                rp = child.resolve()
                if rp not in seen:
                    seen.add(rp)
                    found.append(rp)
    return found


def is_fusion_user_dir(path: Path) -> bool:
    if (path / "logs").is_dir() or (path / "W.login").is_dir() or (path / "MRU.xml").is_file():
        return True
    return any(path.glob("NsCloudBrowserCache_*.dat"))


# ---------------------------------------------------------------------------
# Subcommand 1: inspect-3mf
# ---------------------------------------------------------------------------


def iter_3mf_paths(inputs: Iterable[Path], recursive: bool) -> list[Path]:
    out: list[Path] = []
    for raw in inputs:
        p = raw.expanduser()
        if p.is_file():
            out.append(p)
        elif p.is_dir():
            pattern = "**/*.3mf" if recursive else "*.3mf"
            out.extend(sorted(f for f in p.glob(pattern) if f.is_file()))
        else:
            print(f"Warning: path not found: {p}", file=sys.stderr)
    return out


def inspect_single_3mf(path: Path, thumbnails_dir: Path | None) -> None:
    st = path.stat()
    ts = format_timestamps(st)
    print(f"=== {path.name} ===")
    print(f"  Path:        {path.resolve()}")
    print(f"  Size:        {st.st_size:,} bytes")
    print(f"  Modified:    {ts['mtime_local']}  (UTC: {ts['mtime_utc']})")
    if "created_local" in ts:
        print(f"  Created:     {ts['created_local']}  (UTC: {ts['created_utc']})")

    if not zipfile.is_zipfile(path):
        print("  Error: not a valid ZIP/3MF archive.")
        return

    with zipfile.ZipFile(path) as zf:
        entries = zf.namelist()
        is_slicer = any(
            e.startswith("Metadata/plate_")
            or e in ("Metadata/model_settings.config", "Metadata/project_settings.config", "Metadata/slice_info.config")
            for e in entries
        )
        print(f"  Kind:        {'Slicer 3MF (Bambu/Orca/Prusa)' if is_slicer else 'Direct CAD/Fusion 3MF'}")
        print(f"  Entries ({len(entries)}): {', '.join(entries[:12])}{' ...' if len(entries) > 12 else ''}")

        # Inspect .model XML files without parsing millions of vertices into a DOM
        model_files = [e for e in entries if e.lower().endswith(".model")]
        for mf in model_files:
            raw = zf.read(mf).decode("utf-8", errors="replace")
            metas = re.findall(r'<metadata\b([^>]*)>(.*?)</metadata>', raw, flags=re.S)
            objs = re.findall(r'<object\b([^>]*)>', raw)
            if metas or objs:
                print(f"  Model XML ({mf}):")
            for attrs, val in metas:
                name_m = re.search(r'name="([^"]+)"', attrs)
                mname = name_m.group(1) if name_m else "?"
                val_clean = " ".join(val.strip().split())
                if val_clean:
                    print(f"    <metadata name={mname!r}>: {val_clean}")
            for attrs in objs:
                oid = re.search(r'id="([^"]+)"', attrs)
                oname = re.search(r'name="([^"]+)"', attrs)
                otype = re.search(r'type="([^"]+)"', attrs)
                print(
                    f"    <object id={oid.group(1) if oid else '?'!r} "
                    f"name={oname.group(1) if oname else None!r} "
                    f"type={otype.group(1) if otype else '?'!r}>"
                )

        # Slicer metadata files (often preserve original imported filename/object names)
        for cfg in ("Metadata/model_settings.config", "Metadata/slice_info.config"):
            if cfg in entries:
                cfg_text = zf.read(cfg).decode("utf-8", errors="replace")
                interesting = re.findall(
                    r'<metadata\b[^>]*key="(name|source_file|source_object_id|plate_name)"[^>]*value="([^"]*)"',
                    cfg_text,
                )
                if interesting:
                    print(f"  Slicer config ({cfg}):")
                    seen_pairs: set[tuple[str, str]] = set()
                    for k, v in interesting:
                        if v and (k, v) not in seen_pairs:
                            seen_pairs.add((k, v))
                            print(f"    {k} = {v!r}")

        # Extract embedded thumbnails
        if thumbnails_dir is not None:
            thumbnails_dir.mkdir(parents=True, exist_ok=True)
            thumb_candidates = [
                e for e in entries
                if e.lower().endswith(".png")
                and (
                    e.lower() == "metadata/thumbnail.png"
                    or re.match(r"metadata/plate_\d+\.png$", e.lower())
                    or "thumbnail" in e.lower()
                )
            ]
            for tc in thumb_candidates:
                img_bytes = zf.read(tc)
                if not img_bytes.startswith(PNG_MAGIC):
                    continue
                suffix = "" if tc.lower() == "metadata/thumbnail.png" else "_" + sanitize_filename(Path(tc).stem)
                out_path = thumbnails_dir / f"export_{sanitize_filename(path.stem)}{suffix}.png"
                out_path.write_bytes(img_bytes)
                print(f"  Thumbnail:   {out_path}")


def cmd_inspect_3mf(args: argparse.Namespace) -> int:
    paths = iter_3mf_paths([Path(p) for p in args.paths], args.recursive)
    if not paths:
        print("No .3mf files found.", file=sys.stderr)
        return 1
    thumb_dir = Path(args.thumbnails_dir).expanduser().resolve() if args.thumbnails_dir else None
    for p in paths:
        inspect_single_3mf(p, thumb_dir)
    return 0


# ---------------------------------------------------------------------------
# Subcommand 2: locate-fusion
# ---------------------------------------------------------------------------


def summarize_logs(logs_dir: Path) -> str:
    if not logs_dir.is_dir():
        return "not found"
    app_logs = sorted(logs_dir.glob("AppLogFile*.log"))
    if not app_logs:
        return "0 AppLogFile*.log files"
    timestamps: list[str] = []
    for lf in app_logs:
        m = APP_LOG_TS_RE.search(lf.name)
        if m:
            y, mo, d, h, mi, s = m.groups()
            timestamps.append(f"{y}-{mo}-{d} {h}:{mi}:{s}")
        else:
            st = lf.stat()
            timestamps.append(dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"))
    timestamps.sort()
    return f"{len(app_logs)} AppLogFile(s), range {timestamps[0]} .. {timestamps[-1]}"


def cmd_locate_fusion(args: argparse.Namespace) -> int:
    explicit = Path(args.fusion_dir) if args.fusion_dir else None
    user_dirs = discover_fusion_user_dirs(explicit)
    print(f"Platform: {sys.platform}")
    if not user_dirs:
        print("No Autodesk Fusion user data directories found.", file=sys.stderr)
        return 1

    for udir in user_dirs:
        print(f"\n=== Fusion User Dir: {udir} ===")
        caches = sorted(udir.glob("NsCloudBrowserCache_*.dat"))
        print(f"  Cloud browser caches ({len(caches)}):")
        for c in caches:
            st = c.stat()
            mtime = dt.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            print(f"    - {c.name} ({st.st_size / (1024 * 1024):.1f} MB, mtime {mtime})")
        print(f"  Logs:        {summarize_logs(udir / 'logs')}")
        mru = udir / "MRU.xml"
        print(f"  MRU.xml:     {'present' if mru.is_file() else 'missing'}")
        mc = udir / "W.login" / "MilestoneCacheData.dat"
        print(f"  Milestones:  {'present' if mc.is_file() else 'missing'}")
        f_dir = udir / "W.login" / "F"
        if f_dir.is_dir():
            f3d_count = sum(1 for _ in f_dir.rglob("*.f3d"))
            print(f"  W.login/F:   {f3d_count} cached .f3d file(s)")
        else:
            print("  W.login/F:   missing")
    return 0


# ---------------------------------------------------------------------------
# Subcommand 3: search-cache
# ---------------------------------------------------------------------------


def parse_cloud_browser_cache(dat_path: Path) -> dict:
    """Extract folder paths, design lineages, version timestamps, and thumbnails."""
    data = dat_path.read_bytes()

    # 1. Folder URN -> human-readable path (/tenant-.../group-.../Project/Subfolder)
    folder_paths: dict[str, str] = {}
    folder_pat = re.compile(
        URN_PREFIX_RE + rb"fs\.folder:(" + FOLDER_ID_RE + rb").{1,64}?(/tenant-[^\x00-\x1f]+)",
        re.S,
    )
    for m in folder_pat.finditer(data):
        fid = m.group(1).decode("ascii")
        fpath = m.group(2).decode("utf-8", errors="replace")
        if fid not in folder_paths or len(fpath) > len(folder_paths[fid]):
            folder_paths[fid] = fpath

    # 2. Design lineage -> (folder_id, display_name)
    # In Fusion's binary cache, item records store:
    #   <len><urn:adsk.wip*:dm.lineage:ID><len><urn:adsk.wip*:fs.folder:co.FID><len><proj_id><len><name>
    lineage_meta: dict[str, dict] = {}
    item_pat = re.compile(
        URN_PREFIX_RE + rb"dm\.lineage:(" + LINEAGE_ID_RE + rb")(.{1,16}?)"
        + URN_PREFIX_RE + rb"fs\.folder:(" + FOLDER_ID_RE + rb")",
        re.S,
    )
    for m in item_pat.finditer(data):
        lin = m.group(1).decode("ascii")
        fid = m.group(3).decode("ascii")
        pos = m.end()
        # Try exact length-prefixed reads for project_id then display_name
        proj, next_pos = read_len_prefixed_str(data, pos)
        name = None
        if proj is not None and proj.isdigit():
            name, _ = read_len_prefixed_str(data, next_pos)
        if not name:
            # Fallback: scan shortly after folder URN for numeric project id followed by printable name
            tail = data[pos : pos + 260]
            pm = re.search(rb"([0-9]{15,20})(.{1,160})", tail, re.S)
            if pm:
                parts = [p for p in re.split(rb"[\x00-\x1f\x7f-\xff]+", pm.group(2)) if p]
                if parts:
                    name = parts[0].decode("utf-8", errors="replace")
        if name and not name.startswith("urn:"):
            rec = lineage_meta.setdefault(lin, {"name": name, "folder_id": fid, "versions": {}, "thumbnails": {}})
            rec["name"] = name
            rec["folder_id"] = fid

    # 3. Version records: exact length-prefixed vf.<lineage>?version=<N> + UTC ISO timestamp / thumbnail
    vf_pat = re.compile(URN_PREFIX_RE + rb"fs\.file:vf\.(" + LINEAGE_ID_RE + rb")\?version=(\d+)")
    for m in vf_pat.finditer(data):
        exact_urn, urn_end = read_exact_urn(data, m.start())
        if exact_urn:
            vm = re.search(r"vf\.([A-Za-z0-9_-]{22})\?version=(\d+)$", exact_urn)
            if not vm:
                continue
            lin, ver = vm.group(1), int(vm.group(2))
            after = urn_end
        else:
            lin, ver = m.group(1).decode("ascii"), int(m.group(2))
            after = m.end()

        rec = lineage_meta.setdefault(lin, {"name": "?", "folder_id": "?", "versions": {}, "thumbnails": {}})
        rec["versions"].setdefault(ver, None)

        # Look immediately ahead for ISO UTC timestamp or epoch-ms timestamp
        window = data[after : after + 96]
        iso_m = ISO_TS_RE.search(window)
        if iso_m:
            ts_str = iso_m.group(0).decode("ascii")
            rec["versions"][ver] = ts_str
            # Also try extracting display name if lineage_meta didn't have one yet
            if rec["name"] == "?":
                # Pattern after ISO ts: <len><userId><len><userName><len><designName>
                cur = after + iso_m.end()
                s1, cur = read_len_prefixed_str(data, cur)
                s2, cur = read_len_prefixed_str(data, cur)
                s3, _ = read_len_prefixed_str(data, cur)
                if s3 and not s3.startswith("urn:"):
                    rec["name"] = s3
        else:
            ep_m = EPOCH_MS_RE.search(window[:40])
            if ep_m and rec["versions"][ver] is None:
                ms = int(ep_m.group(1))
                ts_dt = dt.datetime.fromtimestamp(ms / 1000.0, tz=dt.timezone.utc)
                rec["versions"][ver] = ts_dt.strftime("%Y-%m-%dT%H:%M:%S+0000")

        # Check for base64 PNG thumbnail attached to this version record
        thumb_window = data[after : after + 256]
        next_urn = thumb_window.find(b"urn:adsk.")
        if next_urn != -1:
            thumb_window = thumb_window[:next_urn]
        b64_marker = thumb_window.find(b"data:image/png;base64,")
        if b64_marker != -1:
            b64_start = after + b64_marker + len(b"data:image/png;base64,")
            b64_m = re.match(rb"[A-Za-z0-9+/=]+", data[b64_start : b64_start + 500_000])
            if b64_m and len(b64_m.group(0)) >= 64:
                rec["thumbnails"][ver] = b64_m.group(0)

    return {"folder_paths": folder_paths, "lineages": lineage_meta}


def readable_folder(folder_paths: dict[str, str], fid: str) -> str:
    raw = folder_paths.get(fid, fid)
    # Strip leading /tenant-.../group-.../ prefix when displaying
    m = re.match(r"^/tenant-[^/]+/group-[^/]+/(.+)$", raw)
    return m.group(1) if m else raw


def parse_mru_xml(mru_path: Path) -> list[dict[str, str]]:
    if not mru_path.is_file():
        return []
    raw = mru_path.read_bytes()
    text = None
    for enc in ("utf-16", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            if "<Documents" in text or "<Document" in text:
                break
        except UnicodeDecodeError:
            continue
    if not text:
        return []
    docs: list[dict[str, str]] = []
    try:
        root = ET.fromstring(text)
        for elem in root.findall(".//Document"):
            docs.append(dict(elem.attrib))
    except ET.ParseError:
        pass
    return docs


def parse_milestones(mc_path: Path) -> list[dict]:
    if not mc_path.is_file():
        return []
    try:
        obj = json.loads(mc_path.read_text(encoding="utf-8", errors="replace"))
        return obj.get("allMilestones", [])
    except (json.JSONDecodeError, OSError):
        return []


def extract_version_thumbnails(
    lin: str,
    rec: dict,
    out_dir: Path,
    hub_tag: str,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    safe_name = sanitize_filename(rec.get("name", lin))
    for ver, b64_bytes in sorted(rec.get("thumbnails", {}).items()):
        try:
            img = base64.b64decode(b64_bytes)
        except Exception:
            continue
        if not img.startswith(PNG_MAGIC):
            continue
        out = out_dir / f"fusion_{safe_name}_v{ver}.png"
        if out.exists():
            out = out_dir / f"fusion_{hub_tag}_{safe_name}_v{ver}.png"
        out.write_bytes(img)
        saved.append(out)
    return saved


def date_in_window(ts_str: str | None, target_date: dt.date | None, window_days: int) -> bool:
    if target_date is None or not ts_str:
        return False
    try:
        d = dt.date.fromisoformat(ts_str[:10])
    except ValueError:
        return False
    return abs((d - target_date).days) <= window_days


def cmd_search_cache(args: argparse.Namespace) -> int:
    explicit = Path(args.fusion_dir) if args.fusion_dir else None
    user_dirs = discover_fusion_user_dirs(explicit)
    if not user_dirs:
        print("No Autodesk Fusion user data directories found.", file=sys.stderr)
        return 1

    target_date = dt.date.fromisoformat(args.date) if args.date else None
    queries = [q.lower() for q in (args.query or [])]
    lineage_filter = set(args.lineage or [])
    thumb_dir = Path(args.extract_thumbnails).expanduser().resolve() if args.extract_thumbnails else None

    for udir in user_dirs:
        print(f"============================================================")
        print(f"Fusion User Dir: {udir}")
        print(f"Logs coverage:   {summarize_logs(udir / 'logs')}")

        combined_lineages: dict[str, tuple[str, dict, dict]] = {}  # lin -> (hub, rec, folder_paths)

        for dat_path in sorted(udir.glob("NsCloudBrowserCache_*.dat")):
            hub = dat_path.stem.replace("NsCloudBrowserCache_", "")
            parsed = parse_cloud_browser_cache(dat_path)
            fpaths = parsed["folder_paths"]
            lineages = parsed["lineages"]

            print(f"\n--- Cloud Cache: {dat_path.name} ({len(lineages)} designs, {len(fpaths)} folders) ---")

            # Date-window hits
            if target_date is not None:
                date_hits: list[tuple[str, str, int, str, str]] = []
                for lin, rec in lineages.items():
                    folder = readable_folder(fpaths, rec["folder_id"])
                    for ver, ts in rec["versions"].items():
                        if date_in_window(ts, target_date, args.window_days):
                            date_hits.append((ts or "", rec["name"], ver, folder, lin))
                date_hits.sort()
                print(f"  Versions within {target_date} ± {args.window_days}d (UTC): {len(date_hits)}")
                for ts, name, ver, folder, lin in date_hits:
                    has_thumb = " [thumb]" if ver in lineages[lin]["thumbnails"] else ""
                    print(f"    {ts}  {name} v{ver}{has_thumb}  |  {folder}  |  {lin}")
                    combined_lineages[lin] = (hub, lineages[lin], fpaths)

            # Query hits
            if queries:
                q_hits: list[tuple[str, str, str, list[int]]] = []
                for lin, rec in lineages.items():
                    folder = readable_folder(fpaths, rec["folder_id"])
                    haystack = f"{rec['name']} {folder} {lin}".lower()
                    if any(q in haystack for q in queries):
                        vers = sorted(rec["versions"].keys())
                        q_hits.append((rec["name"], folder, lin, vers))
                        combined_lineages[lin] = (hub, rec, fpaths)
                q_hits.sort()
                print(f"  Query matches ({', '.join(queries)}): {len(q_hits)}")
                for name, folder, lin, vers in q_hits[:50]:
                    v_summary = f"v{vers[0]}..v{vers[-1]} ({len(vers)} cached)" if vers else "no cached versions"
                    print(f"    {name}  |  {folder}  |  {lin}  |  {v_summary}")

            # Explicit lineage inspection
            for lin in sorted(lineage_filter):
                if lin in lineages:
                    rec = lineages[lin]
                    folder = readable_folder(fpaths, rec["folder_id"])
                    print(f"\n  [Lineage Detail] {rec['name']} ({lin})")
                    print(f"    Folder: {folder}")
                    for ver, ts in sorted(rec["versions"].items()):
                        has_thumb = " [thumb]" if ver in rec["thumbnails"] else ""
                        print(f"    v{ver:<4}  {ts or '(timestamp not cached)'}{has_thumb}")
                    combined_lineages[lin] = (hub, rec, fpaths)

        # Extract thumbnails for matched lineages
        if thumb_dir is not None and combined_lineages:
            print(f"\n--- Extracted Fusion Version Thumbnails ({thumb_dir}) ---")
            for lin, (hub, rec, _) in sorted(combined_lineages.items()):
                if lineage_filter and lin not in lineage_filter:
                    continue
                saved = extract_version_thumbnails(lin, rec, thumb_dir, hub)
                for p in saved:
                    print(f"  {p}")

        # Milestones
        milestones = parse_milestones(udir / "W.login" / "MilestoneCacheData.dat")
        if milestones:
            matched_ms = []
            for entry in milestones:
                lin = entry.get("lineage", "").split(":")[-1]
                ts_raw = entry.get("timeStamp", "")
                ts_iso = (
                    f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]}T{ts_raw[9:11]}:{ts_raw[11:13]}:{ts_raw[13:15]}"
                    if len(ts_raw) >= 15
                    else ts_raw
                )
                hit = (
                    lin in combined_lineages
                    or lin in lineage_filter
                    or date_in_window(ts_iso, target_date, args.window_days)
                    or any(
                        date_in_window(d.get("createTime"), target_date, args.window_days)
                        or any(q in (d.get("milestoneName") or "").lower() for q in queries)
                        for d in entry.get("data", [])
                    )
                )
                if hit:
                    matched_ms.append((ts_iso, lin, entry.get("data", [])))
            if matched_ms:
                print(f"\n--- MilestoneCacheData.dat matches ({len(matched_ms)}) ---")
                for ts_iso, lin, data_list in matched_ms:
                    name = combined_lineages[lin][1]["name"] if lin in combined_lineages else "?"
                    print(f"  touched={ts_iso}  {name}  ({lin})")
                    for d in data_list:
                        print(
                            f"    v{d.get('versionNum')}  milestone={d.get('milestoneName')!r}  "
                            f"created={d.get('createTime')}  latest={d.get('isLatestMilestone')}"
                        )

        # MRU.xml (UTF-16)
        mru_docs = parse_mru_xml(udir / "MRU.xml")
        if mru_docs and (queries or not target_date):
            mru_hits = [
                d for d in mru_docs
                if not queries
                or any(q in (d.get("DisplayName", "") + " " + d.get("Path", "")).lower() for q in queries)
            ]
            if mru_hits:
                print(f"\n--- MRU.xml matches ({len(mru_hits)}) ---")
                for d in mru_hits[:20]:
                    print(f"  {d.get('DisplayName', '?')}  |  {d.get('Path', '?')}")

        # Optional W.login/F cached .f3d search
        if args.search_f3d:
            f_dir = udir / "W.login" / "F"
            if f_dir.is_dir():
                print(f"\n--- W.login/F cached .f3d scan ---")
                for f3d in sorted(f_dir.rglob("*.f3d")):
                    st = f3d.stat()
                    ts_utc = dt.datetime.fromtimestamp(st.st_mtime, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    name_hit = any(q in f3d.name.lower() for q in queries) if queries else False
                    date_hit = date_in_window(ts_utc, target_date, args.window_days)
                    content_hits: list[str] = []
                    if queries and zipfile.is_zipfile(f3d):
                        try:
                            with zipfile.ZipFile(f3d) as zf:
                                for zname in zf.namelist():
                                    if zname.lower().endswith((".dat", ".json", ".xml", ".txt", ".manifest")):
                                        blob = zf.read(zname).lower()
                                        for q in queries:
                                            if q.encode("utf-8") in blob and q not in content_hits:
                                                content_hits.append(q)
                        except (zipfile.BadZipFile, OSError):
                            pass
                    if name_hit or date_hit or content_hits:
                        extra = f" content_hits={content_hits}" if content_hits else ""
                        print(f"  {ts_utc}  {f3d.relative_to(f_dir)}{extra}")

        # Optional logs search
        if args.search_logs:
            logs_dir = udir / "logs"
            if logs_dir.is_dir():
                print(f"\n--- AppLogFile*.log search ---")
                terms = queries + [".3mf"] if queries else [".3mf"]
                hit_count = 0
                for lf in sorted(logs_dir.glob("AppLogFile*.log")):
                    try:
                        with lf.open("r", encoding="utf-8", errors="replace") as fh:
                            for lineno, line in enumerate(fh, 1):
                                low = line.lower()
                                if any(t in low for t in terms):
                                    print(f"  {lf.name}:{lineno}: {line.strip()[:200]}")
                                    hit_count += 1
                                    if hit_count >= 60:
                                        print("  ... (truncated at 60 log lines)")
                                        break
                    except OSError:
                        continue
                    if hit_count >= 60:
                        break
                if hit_count == 0:
                    print("  No matching lines in retained AppLogFile*.log files.")

    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Trace exported 3MF files back to their source Autodesk Fusion design and version."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_3mf = sub.add_parser("inspect-3mf", help="Inspect timestamps, internal XML metadata, and thumbnails of 3MF file(s).")
    p_3mf.add_argument("paths", nargs="+", help="One or more .3mf files or directories containing .3mf files.")
    p_3mf.add_argument("--recursive", action="store_true", help="Scan directories recursively for .3mf files.")
    p_3mf.add_argument("--thumbnails-dir", help="Optional directory to extract embedded PNG thumbnails into.")
    p_3mf.set_defaults(func=cmd_inspect_3mf)

    p_loc = sub.add_parser("locate-fusion", help="Locate local Autodesk Fusion user data directories and log coverage.")
    p_loc.add_argument("--fusion-dir", help="Explicit Fusion root or <USER_ID> directory override.")
    p_loc.set_defaults(func=cmd_locate_fusion)

    p_search = sub.add_parser("search-cache", help="Search Fusion local caches (cloud browser cache, milestones, MRU, .f3d, logs).")
    p_search.add_argument("--fusion-dir", help="Explicit Fusion root or <USER_ID> directory override.")
    p_search.add_argument("--date", help="Target UTC date (YYYY-MM-DD) matching the 3MF export.")
    p_search.add_argument("--window-days", type=int, default=1, help="Days before/after --date to include (default: 1).")
    p_search.add_argument("--query", nargs="+", help="Case-insensitive keyword(s) to match against design/folder/milestone names.")
    p_search.add_argument("--lineage", nargs="+", help="Exact 22-char Autodesk lineage ID(s) to inspect in full detail.")
    p_search.add_argument("--extract-thumbnails", help="Directory to save extracted Fusion version PNG thumbnails into.")
    p_search.add_argument("--search-f3d", action="store_true", help="Also scan locally cached .f3d archives under W.login/F/.")
    p_search.add_argument("--search-logs", action="store_true", help="Also search retained logs/AppLogFile*.log files.")
    p_search.set_defaults(func=cmd_search_cache)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
