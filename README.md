# Local Chat Reader 2.3.0

A cross-platform assistant Skill for scoped local WeChat and PC QQ reading, summaries, and exports through trusted readers installed separately.

## Capabilities

- Exact conversation and timezone-aware `[start, end)` message windows.
- QQ exact-window reads can copy cached images into `--media-dir`; JSON lists each media item's status and copied path.
- QQ snapshot freshness metadata and stale warnings when the configured original database is available.
- Safe image cache path checks and safe generated filenames.
- WeChat non-text messages retain numeric type-code placeholders and do not invent sender identities.

## Media limits

Only QQ images already present in the local cache can be copied. An uncached image cannot be fetched by this backend. QQ voice and video remain typed placeholders because the verified reader exposes no local paths or playback interface. The WeChat adapter preserves non-text type codes but does not decode media.

For QQ summaries and exports, use the exact-window adapter with `--media-dir` under the selected output or work folder. Inspect included images for summaries and include available image files in exports. Report every media item that was not included.

## Dependencies and tests

The adapters use Python's standard library. A separate trusted WorkBuddy WeChat or QQ reader must be installed and configured on the user's machine. The test suite uses only temporary synthetic SQLite databases and fake readers; it does not read real chat data.

From this repository root:

```bash
python -m unittest discover -s tests -v
```

## Install

Install this repository folder as the `local-chat-reader` Skill in the target assistant's supported Skills directory. Do not commit populated configs, databases, keys, exported chat files, or screenshots.
