"""Synthetic end-to-end tests for exact-window adapters. No real chat data is used."""

import datetime as dt
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
WECHAT_ADAPTER = ROOT / "scripts" / "read_wechat_exact.py"
QQ_ADAPTER = ROOT / "scripts" / "read_qq_exact.py"
START = "2026-12-14T10:00:00+08:00"
END = "2026-12-21T10:00:00+08:00"


def stamp(value):
    return int(dt.datetime.fromisoformat(value).timestamp())


def write(path, content):
    path.write_text(content, encoding="utf-8")
    return path


class AdapterTests(unittest.TestCase):
    def run_adapter(self, script, reader, chat, start=START, end=END, extra_args=()):
        result = subprocess.run(
            [sys.executable, str(script), "--reader", str(reader), "--chat", chat,
             "--start", start, "--end", end, *map(str, extra_args)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError:
            payload = {"stdout": result.stdout, "stderr": result.stderr}
        return result.returncode, payload

    def make_wechat(self, folder, names=None):
        db = folder / "wechat.sqlite"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE Msg_test (local_type INTEGER, create_time INTEGER, message_content BLOB)")
        con.executemany(
            "INSERT INTO Msg_test VALUES (?, ?, ?)",
            [(1, stamp(START), "at_start".encode()),
             (1, stamp("2026-12-15T12:00:00+08:00"), "inside".encode()),
             (1, stamp(END), "at_end".encode()),
             (1, stamp("2026-12-14T09:59:59+08:00"), "outside".encode()),
             (3, stamp("2026-12-16T12:00:00+08:00"), b"media")],
        )
        con.commit()
        con.close()
        names = names or {"test@chatroom": "Test Group"}
        source = folder / "fake_wechat_reader.py"
        write(source, "\n".join([
            f"CONTACT_DB = {str(db)!r}",
            "text_factory = lambda value: value.decode('utf-8', 'replace') if isinstance(value, bytes) else value",
            f"NAMES = {names!r}",
            "def load_nicknames(): return NAMES",
            "def table_of(username): return CONTACT_DB, 'Msg_test'",
            "def clean_content(raw, names): return raw.decode('utf-8'), 'Tester'",
        ]))
        return source

    def make_qq(self, folder, aliases=None):
        db = folder / "qq.sqlite"
        image_dir = folder / "Image"
        image_dir.mkdir()
        source_dir = folder / "qq_source"
        source_dir.mkdir()
        source_db = source_dir / "Msg3.0.db"
        source_db.write_bytes(b"source")
        con = sqlite3.connect(db)
        for table in ("group_1", "group_2"):
            con.execute(f'CREATE TABLE "{table}" (Time INTEGER, SenderUin TEXT, MsgContent BLOB)')
        con.executemany(
            'INSERT INTO "group_1" VALUES (?, ?, ?)',
            [(stamp(START), "111", json.dumps({"nick": "Tester", "parts": [["text", "at_start"]]}).encode()),
             (stamp("2026-12-15T12:00:00+08:00"), "111", json.dumps({"nick": "Tester", "parts": [["text", "inside"]]}).encode()),
             (stamp(END), "111", json.dumps({"nick": "Tester", "parts": [["text", "at_end"]]}).encode()),
             (stamp("2026-12-14T09:59:59+08:00"), "111", json.dumps({"nick": "Tester", "parts": [["text", "outside"]]}).encode()),
             (stamp("2026-12-16T12:00:00+08:00"), "111", json.dumps({"nick": "Tester", "parts": [["img", {"hash": "x", "path": "UserDataImage:Group2\\aa\\bb\\pic.jpg"}]]}).encode())],
        )
        con.commit()
        con.close()
        aliases = aliases or {"group_1": "Test Group"}
        source = folder / "fake_qq_reader.py"
        write(source, "\n".join([
            f"DB_PATH = {str(db)!r}",
            f"IMAGE_DIR = {str(image_dir)!r}",
            f"QQ_DIR = {str(source_dir)!r}",
            f"ALIASES = {aliases!r}",
            "def image_base(): return IMAGE_DIR",
            "def load_cfg(): return {'qq_data_dir': QQ_DIR}",
            "def conv_tables(cur): return [r[0] for r in cur.execute(\"SELECT name FROM sqlite_master WHERE type='table'\")]",
            "def load_aliases(): return ALIASES",
            "def parse_msg(raw): return __import__('json').loads(raw.decode('utf-8'))",
        ]))
        return source

    def test_wechat_reads_only_exact_window_and_counts_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, data = self.run_adapter(WECHAT_ADAPTER, self.make_wechat(Path(tmp)), "Test Group")
        self.assertEqual(code, 0)
        self.assertEqual(data["message_count"], 3)
        self.assertEqual(data["text_count"], 2)
        self.assertEqual(data["non_text_count"], 1)
        self.assertEqual([m["text"] for m in data["messages"]], [
            "at_start", "inside", "[非文字消息 type=3，媒体内容未读取]"
        ])
        self.assertEqual(data["messages"][-1]["kind"], "non_text")
        self.assertEqual(data["messages"][-1]["sender"], "未知成员")
        self.assertIn("非文字消息", json.dumps(data, ensure_ascii=False))
        self.assertNotIn("outside", json.dumps(data))
        self.assertNotIn("at_end", json.dumps(data))

    def test_wechat_stops_on_duplicate_exact_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_wechat(Path(tmp), {"test1@chatroom": "Test Group", "test2@chatroom": "Test Group"})
            code, data = self.run_adapter(WECHAT_ADAPTER, source, "Test Group")
        self.assertEqual(code, 2)
        self.assertEqual(data["error"], "exact_group_not_unique")

    def test_qq_reads_only_exact_window_and_counts_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, data = self.run_adapter(QQ_ADAPTER, self.make_qq(Path(tmp)), "Test Group")
        self.assertEqual(code, 0)
        self.assertEqual(data["message_count"], 3)
        self.assertEqual(data["text_count"], 2)
        self.assertEqual(data["non_text_count"], 1)
        self.assertEqual([m["text"] for m in data["messages"]], [
            "at_start", "inside", "[img，not_cached_locally]"
        ])
        self.assertEqual(data["messages"][-1]["kind"], "non_text")
        self.assertEqual(data["type_counts"], {"text": 2, "img": 1})
        self.assertNotIn("outside", json.dumps(data))
        self.assertNotIn("at_end", json.dumps(data))

    def test_qq_media_dir_copies_cached_thumbnail_and_sanitizes_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = self.make_qq(folder)
            thumbnail = folder / "Image" / "Group2" / "aa" / "bb"
            thumbnail.mkdir(parents=True)
            (thumbnail / "pic_tmb.jpg").write_bytes(b"synthetic image")
            out = folder / "out"
            # Inject a suspicious hash to ensure it cannot become filename syntax.
            data_db = folder / "qq.sqlite"
            con = sqlite3.connect(data_db)
            con.execute('UPDATE "group_1" SET MsgContent=? WHERE Time=?',
                        (json.dumps({"nick": "Tester", "parts": [["img", {"hash": "../bad!", "path": "UserDataImage:Group2\\aa\\bb\\pic.jpg"}]]}).encode(), stamp("2026-12-16T12:00:00+08:00")))
            con.commit(); con.close()
            code, data = self.run_adapter(QQ_ADAPTER, source, "Test Group", extra_args=("--media-dir", out))
            self.assertEqual(code, 0)
            self.assertEqual(data["media_items"][0]["status"], "included")
            copied = Path(data["media_items"][0]["file"])
            self.assertEqual(copied.read_bytes(), b"synthetic image")
            self.assertNotIn("..", copied.name)
            self.assertNotIn("!", copied.name)

    def test_qq_uncached_image_is_reported_without_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            code, data = self.run_adapter(QQ_ADAPTER, self.make_qq(folder), "Test Group",
                                          extra_args=("--media-dir", folder / "out"))
        self.assertEqual(code, 0)
        self.assertEqual(data["media_items"][0]["status"], "not_cached_locally")

    def test_qq_traversal_image_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = self.make_qq(folder)
            con = sqlite3.connect(folder / "qq.sqlite")
            con.execute('UPDATE "group_1" SET MsgContent=? WHERE Time=?',
                        (json.dumps({"nick": "Tester", "parts": [["img", {"hash": "x", "path": "UserDataImage:../outside.jpg"}]]}).encode(), stamp("2026-12-16T12:00:00+08:00")))
            con.commit(); con.close()
            code, data = self.run_adapter(QQ_ADAPTER, source, "Test Group",
                                          extra_args=("--media-dir", folder / "out"))
        self.assertEqual(code, 0)
        self.assertEqual(data["media_items"][0]["status"], "unsafe_media_path")

    def test_qq_stale_source_sets_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = self.make_qq(folder)
            source_db = folder / "qq_source" / "Msg3.0.db"
            snapshot_mtime = (folder / "qq.sqlite").stat().st_mtime
            import os
            os.utime(source_db, (snapshot_mtime + 120, snapshot_mtime + 120))
            code, data = self.run_adapter(QQ_ADAPTER, source, "Test Group")
        self.assertEqual(code, 0)
        self.assertTrue(data["is_stale"])
        self.assertTrue(data["warnings"])

    def test_qq_stops_on_duplicate_aliases(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_qq(Path(tmp), {"group_1": "Test Group", "group_2": "Test Group"})
            code, data = self.run_adapter(QQ_ADAPTER, source, "Test Group")
        self.assertEqual(code, 2)
        self.assertEqual(data["error"], "exact_group_not_unique")

    def test_non_group_match_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_wechat(Path(tmp), {"buddy_1": "Test Group"})
            code, data = self.run_adapter(WECHAT_ADAPTER, source, "Test Group")
        self.assertEqual(code, 2)
        self.assertEqual(data["error"], "exact_match_is_not_a_group")

    def test_timezone_is_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_wechat(Path(tmp))
            result = subprocess.run(
                [sys.executable, str(WECHAT_ADAPTER), "--reader", str(source), "--chat", "Test Group",
                 "--start", "2026-12-14T10:00:00", "--end", END],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("timestamps must include a timezone offset", result.stderr)

    def test_fractional_seconds_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_wechat(Path(tmp))
            result = subprocess.run(
                [sys.executable, str(WECHAT_ADAPTER), "--reader", str(source), "--chat", "Test Group",
                 "--start", "2026-12-14T10:00:00.500+08:00", "--end", END],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("timestamps must use whole-second precision", result.stderr)

    def test_qq_exact_table_id_precedes_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_qq(Path(tmp), {"group_1": "group_2"})
            code, data = self.run_adapter(QQ_ADAPTER, source, "group_2")
        self.assertEqual(code, 0)
        self.assertEqual(data["chat"], "group_2")
        self.assertEqual(data["message_count"], 0)

    def test_empty_interval_returns_null_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = self.make_wechat(Path(tmp))
            code, data = self.run_adapter(
                WECHAT_ADAPTER, source, "Test Group",
                "2026-12-19T00:00:00+08:00", "2026-12-19T00:00:01+08:00",
            )
        self.assertEqual(code, 0)
        self.assertEqual(data["message_count"], 0)
        self.assertIsNone(data["first_message"])
        self.assertIsNone(data["last_message"])


if __name__ == "__main__":
    unittest.main()
