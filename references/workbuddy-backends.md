# WorkBuddy backend notes

These notes describe the reader interfaces audited for WorkBuddy 5.13.2 on one Windows machine. They are integration guidance, not portable paths or guarantees for other versions.

## WeChat

The installed WorkBuddy reader exposes `status`, `chats`, `read`, `media`, `export`, and `refresh`. Its `read` command supports `--days`, `--start YYYY-MM-DD`, and `--end YYYY-MM-DD`. Conversation lookup accepts a substring and selects the first result if multiple names match. `--days 7` rounds its start to local midnight, so it is not exactly the trailing 168 hours. Use `read_wechat_exact.py` only after verifying its expected source interface; it requires one exact display-name match and uses timezone-aware epoch bounds with whole-second precision. SQLite `mode=ro` protects the main database from writes; WAL access can still depend on readable `-wal`/`-shm` files and may create a `-shm` sidecar if the directory permits it.

## PC QQ

The installed WorkBuddy reader exposes `status`, `chats`, `read`, `export`, and `digest`. Conversations are table IDs (`group_<id>` / `buddy_<id>`); optional aliases map IDs to visible names. Numeric suffix matching selects the first table match and must not be used when ambiguous. Its `--start` and `--end` options accept dates, not timestamps; `--days 7` also rounds to local midnight. Use `read_qq_exact.py` with a unique exact group table ID or unique confirmed alias for exact timestamp bounds.

The QQ reader consumes an existing decrypted snapshot. Its separate refresh/decryption scripts may attach to or restart QQ, acquire database keys, or require reauthentication. This package does not run them. Explain current verified side effects and obtain authorization before any such action. The adapter uses whole-second time bounds and SQLite `mode=ro`; WAL sidecar behavior follows the same conditions described above.

The exact-window adapter compares the snapshot modification time with `Msg3.0.db` under the configured `qq_data_dir`, when present. It reports both times and flags the snapshot as stale when the source is over 60 seconds newer. If the source path is unavailable, freshness is unknown. `qq_export.py` checks and warns on stale snapshots in status, read, export, and digest operations, including when the selected query returned messages.

The export command copies only image files already present below the configured image cache. It writes `missing_images.json` with a reason for every image it could not copy and does not attempt server retrieval. QQ voice and video parsing currently exposes hashes only; no local media path or playback interface is verified. Open or scroll to the needed messages in the QQ client, then rerun export to let QQ populate its local image cache. This may still fail if the client does not cache the media.

## Capability check

Before using either adapter:

1. Inspect `--help` and the reader source in the current installation.
2. Verify the adapter interface still exists and the source database is already available.
3. Check exact group uniqueness using metadata only.
4. Confirm the requested range in the local timezone and use an exclusive end.
5. If stale-data or WAL handling cannot be determined, report it as unknown rather than assuming the snapshot is complete.
