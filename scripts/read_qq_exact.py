#!/usr/bin/env python3
"""Read one exact PC QQ group over an exact interval via a trusted WorkBuddy reader."""

import argparse
import collections
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
import sqlite3
import re


def load_reader(path):
    spec = importlib.util.spec_from_file_location("trusted_qq_reader", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load reader module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    required = ("conv_tables", "load_aliases", "parse_msg", "DB_PATH")
    if any(not hasattr(module, name) for name in required):
        raise RuntimeError("reader is missing a required interface")
    return module


def parse_time(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError("timestamps must include a timezone offset")
    if parsed.microsecond:
        raise argparse.ArgumentTypeError("timestamps must use whole-second precision")
    return parsed


def cached_image(reader, relative_path):
    """Resolve a QQ image only below the backend's configured image cache."""
    if not relative_path or not hasattr(reader, "image_base"):
        return None, "image_cache_unavailable"
    base = reader.image_base()
    if not base or not os.path.isdir(base):
        return None, "image_cache_unavailable"
    rel = relative_path.split(":", 1)[1] if ":" in relative_path else relative_path
    rel = rel.replace("\\", "/")
    if rel.startswith("/") or any(part == ".." for part in rel.split("/")):
        return None, "unsafe_media_path"
    root = os.path.realpath(base)
    candidate = os.path.realpath(os.path.join(root, *rel.split("/")))
    try:
        if os.path.commonpath([root, candidate]) != root:
            return None, "unsafe_media_path"
    except ValueError:
        return None, "unsafe_media_path"
    paths = [candidate]
    stem, extension = os.path.splitext(candidate)
    paths.append(stem + "_tmb" + extension)
    for path in paths:
        if os.path.isfile(path):
            return path, None
    return None, "not_cached_locally"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", required=True, help="trusted qq_export.py path")
    parser.add_argument("--chat", required=True, help="exact group_<id> table ID or confirmed alias")
    parser.add_argument("--start", required=True, type=parse_time, help="inclusive ISO timestamp with offset")
    parser.add_argument("--end", required=True, type=parse_time, help="exclusive ISO timestamp with offset")
    parser.add_argument("--media-dir", help="copy cached images from this exact interval into this directory")
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("--start must be earlier than --end")

    reader = load_reader(args.reader)
    db_path = reader.DB_PATH
    if not os.path.isfile(db_path):
        print(json.dumps({"error": "decrypted_snapshot_unavailable"}))
        return 3

    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        cur = con.cursor()
        tables = reader.conv_tables(cur)
        aliases = reader.load_aliases()
        if args.chat in tables:
            matches = [args.chat]
        else:
            matches = [table for table in tables if aliases.get(table) == args.chat]
        if len(matches) != 1:
            print(json.dumps({"error": "exact_group_not_unique", "match_count": len(matches)}))
            return 2
        table = matches[0]
        if not table.startswith("group_"):
            print(json.dumps({"error": "exact_match_is_not_a_group"}))
            return 2

        safe_table = table.replace('"', '""')
        rows = cur.execute(
            f'SELECT Time, SenderUin, MsgContent FROM "{safe_table}" '
            "WHERE Time >= ? AND Time < ? ORDER BY Time",
            (int(args.start.timestamp()), int(args.end.timestamp())),
        ).fetchall()
    finally:
        con.close()

    snapshot_mtime = os.path.getmtime(db_path)
    cfg = reader.load_cfg() if hasattr(reader, "load_cfg") else {}
    qq_data_dir = cfg.get("qq_data_dir") if isinstance(cfg, dict) else None
    source_path = os.path.join(qq_data_dir, "Msg3.0.db") if qq_data_dir else None
    source_mtime = os.path.getmtime(source_path) if source_path and os.path.isfile(source_path) else None
    is_stale = source_mtime is not None and source_mtime > snapshot_mtime + 60
    warnings = ["stale_snapshot: source database is newer than decrypted snapshot"] if is_stale else []
    if is_stale:
        print("[!] QQ 解密快照可能过期：原始数据库更新时间晚于解密快照；结果可能缺少较新消息。", file=sys.stderr)

    sender_ids = {}
    messages = []
    type_counts = collections.Counter()
    text_count = 0
    non_text_count = 0
    unparsed_count = 0
    mixed_text_media_count = 0
    media_items = []
    if args.media_dir:
        os.makedirs(args.media_dir, exist_ok=True)
    for timestamp, sender_id, raw in rows:
        parsed = reader.parse_msg(raw)
        parts = parsed.get("parts", [])
        rendered = []
        message_media = []
        has_text = False
        for kind, value in parts:
            kind = str(kind)
            type_counts[kind] += 1
            if kind == "text":
                has_text = True
                rendered.append(str(value))
            else:
                media_item = {"type": kind, "status": "not_supported_by_verified_backend"}
                if kind == "img" and isinstance(value, dict):
                    source, reason = cached_image(reader, value.get("path", ""))
                    media_item["status"] = reason or "cached_locally"
                    if value.get("hash"):
                        media_item["hash"] = str(value["hash"])
                    if source and args.media_dir:
                        extension = os.path.splitext(source)[1] or ".jpg"
                        safe_hash = re.sub(r"[^A-Za-z0-9_-]", "", str(value.get("hash") or "image"))[:12] or "image"
                        filename = f"msg_{len(messages) + 1:05d}_{len(media_items) + 1:03d}_{safe_hash}{extension}"
                        target = os.path.join(args.media_dir, filename)
                        try:
                            shutil.copyfile(source, target)
                            media_item["status"] = "included"
                            media_item["file"] = os.path.abspath(target)
                        except OSError:
                            media_item["status"] = "copy_failed"
                    elif source:
                        media_item["file_available"] = True
                message_media.append(media_item)
                media_items.append(dict(media_item, message_index=len(messages) + 1))
                rendered.append(f"[{kind}，{media_item['status']}]")
        if has_text:
            text_count += 1
            if any(str(kind) != "text" for kind, _ in parts):
                mixed_text_media_count += 1
        else:
            non_text_count += 1
            if not parts:
                unparsed_count += 1
        sender = parsed.get("nick") or "member"
        sender_ids.setdefault(sender, len(sender_ids) + 1)
        messages.append({
            "time": dt.datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds"),
            "kind": "text" if has_text else "non_text",
            "sender": f"成员{sender_ids[sender]}",
            "text": "".join(rendered) if rendered else "[空/未知消息，未解码]",
            "media": message_media,
        })

    result = {
        "chat": aliases.get(table) or table,
        "start_inclusive": args.start.isoformat(timespec="seconds"),
        "end_exclusive": args.end.isoformat(timespec="seconds"),
        "message_count": len(rows),
        "text_count": text_count,
        "non_text_count": non_text_count,
        "type_counts": dict(type_counts),
        "part_type_counts": dict(type_counts),
        "unparsed_count": unparsed_count,
        "mixed_text_media_count": mixed_text_media_count,
        "media_items": media_items,
        "media_dir": os.path.abspath(args.media_dir) if args.media_dir else None,
        "first_message": dt.datetime.fromtimestamp(rows[0][0]).astimezone().isoformat(timespec="seconds") if rows else None,
        "last_message": dt.datetime.fromtimestamp(rows[-1][0]).astimezone().isoformat(timespec="seconds") if rows else None,
        "snapshot_mtime": dt.datetime.fromtimestamp(snapshot_mtime).astimezone().isoformat(timespec="seconds"),
        "source_mtime": dt.datetime.fromtimestamp(source_mtime).astimezone().isoformat(timespec="seconds") if source_mtime is not None else None,
        "is_stale": is_stale,
        "warnings": warnings,
        "wal_status": "present" if os.path.exists(db_path + "-wal") else "absent_at_check",
        "messages": messages,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
