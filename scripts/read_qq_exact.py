#!/usr/bin/env python3
"""Read one exact PC QQ group over an exact interval via a trusted WorkBuddy reader."""

import argparse
import collections
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import sys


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reader", required=True, help="trusted qq_export.py path")
    parser.add_argument("--chat", required=True, help="exact group_<id> table ID or confirmed alias")
    parser.add_argument("--start", required=True, type=parse_time, help="inclusive ISO timestamp with offset")
    parser.add_argument("--end", required=True, type=parse_time, help="exclusive ISO timestamp with offset")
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

    sender_ids = {}
    messages = []
    non_text_count = 0
    for timestamp, sender_id, raw in rows:
        parsed = reader.parse_msg(raw)
        text_parts = [value for kind, value in parsed.get("parts", []) if kind == "text"]
        if not text_parts:
            non_text_count += 1
            continue
        sender = parsed.get("nick") or "member"
        sender_ids.setdefault(sender, len(sender_ids) + 1)
        messages.append({
            "time": dt.datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds"),
            "sender": f"成员{sender_ids[sender]}",
            "text": "".join(str(part) for part in text_parts),
        })

    result = {
        "chat": aliases.get(table) or table,
        "start_inclusive": args.start.isoformat(timespec="seconds"),
        "end_exclusive": args.end.isoformat(timespec="seconds"),
        "message_count": len(rows),
        "text_count": len(messages),
        "non_text_count": non_text_count,
        "first_message": dt.datetime.fromtimestamp(rows[0][0]).astimezone().isoformat(timespec="seconds") if rows else None,
        "last_message": dt.datetime.fromtimestamp(rows[-1][0]).astimezone().isoformat(timespec="seconds") if rows else None,
        "snapshot_mtime": dt.datetime.fromtimestamp(os.path.getmtime(db_path)).astimezone().isoformat(timespec="seconds"),
        "wal_status": "present" if os.path.exists(db_path + "-wal") else "absent_at_check",
        "messages": messages,
    }
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
