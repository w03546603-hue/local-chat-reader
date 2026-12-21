#!/usr/bin/env python3
"""Read one exact WeChat group over an exact timestamp interval via a trusted reader."""

import argparse
import collections
import datetime as dt
import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path


def load_reader(path):
    spec = importlib.util.spec_from_file_location("trusted_wechat_reader", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load reader module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    required = ("load_nicknames", "table_of", "clean_content", "text_factory")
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
    parser.add_argument("--reader", required=True, help="trusted wechat_reader.py path")
    parser.add_argument("--chat", required=True, help="exact visible group name")
    parser.add_argument("--start", required=True, type=parse_time, help="inclusive ISO timestamp with offset")
    parser.add_argument("--end", required=True, type=parse_time, help="exclusive ISO timestamp with offset")
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("--start must be earlier than --end")

    reader = load_reader(args.reader)
    names = reader.load_nicknames()
    matches = [(username, name) for username, name in names.items() if name == args.chat]
    if len(matches) != 1:
        print(json.dumps({"error": "exact_group_not_unique", "match_count": len(matches)}))
        return 2
    username, name = matches[0]
    if "@chatroom" not in username:
        print(json.dumps({"error": "exact_match_is_not_a_group"}))
        return 2
    db_path, table = reader.table_of(username)
    if not db_path or not os.path.isfile(db_path):
        print(json.dumps({"error": "message_table_unavailable"}))
        return 3

    # Open the selected message snapshot without permitting SQLite writes.
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.text_factory = reader.text_factory
    try:
        cursor = connection.cursor()
        safe_table = str(table).replace('"', '""')
        cursor.execute(
            f'SELECT local_type, create_time, message_content FROM "{safe_table}" '
            "WHERE create_time >= ? AND create_time < ? ORDER BY create_time",
            (int(args.start.timestamp()), int(args.end.timestamp())),
        )
        rows = cursor.fetchall()
    finally:
        connection.close()

    types = collections.Counter(int(row[0] or 0) for row in rows)
    sender_ids = {}
    messages = []
    text_count = 0
    for message_type, timestamp, raw in rows:
        msg_type = int(message_type or 0)
        is_text = msg_type == 1
        if is_text:
            body, sender = reader.clean_content(raw, names)
            text = str(body)
            text_count += 1
            sender_ids.setdefault(sender, len(sender_ids) + 1)
            sender_label = f"成员{sender_ids[sender]}"
        else:
            # The verified adapter interface exposes only the message type code;
            # do not guess whether it represents an image, voice note, or video.
            sender_label = "未知成员"
            text = f"[非文字消息 type={msg_type}，媒体内容未读取]"
        messages.append({
            "time": dt.datetime.fromtimestamp(timestamp).astimezone().isoformat(timespec="seconds"),
            "kind": "text" if is_text else "non_text",
            "sender": sender_label,
            "type_code": msg_type,
            "text": text,
        })

    snapshot_mtime = None
    if os.path.isfile(db_path):
        snapshot_mtime = dt.datetime.fromtimestamp(
            os.path.getmtime(db_path)
        ).astimezone().isoformat(timespec="seconds")
    result = {
        "chat": name,
        "start_inclusive": args.start.isoformat(timespec="seconds"),
        "end_exclusive": args.end.isoformat(timespec="seconds"),
        "message_count": len(rows),
        "text_count": text_count,
        "non_text_count": len(rows) - text_count,
        "type_counts": dict(types),
        "first_message": dt.datetime.fromtimestamp(rows[0][1]).astimezone().isoformat(timespec="seconds") if rows else None,
        "last_message": dt.datetime.fromtimestamp(rows[-1][1]).astimezone().isoformat(timespec="seconds") if rows else None,
        "snapshot_mtime": snapshot_mtime,
        "wal_status": "present" if os.path.exists(db_path + "-wal") else "absent_at_check",
        "messages": messages,
    }
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
