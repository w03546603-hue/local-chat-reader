# Changelog

## 2.3.0

- Integrate QQ cached-image export directly into the exact-window reader via `--media-dir`.
- Require QQ image inspection for summaries and image inclusion in exports; report missing items explicitly.
- Document that `local-chat-reader` now contains the cached QQ image export workflow without a separate QQ export skill.

## 2.2.0

- Report QQ source and snapshot timestamps and stale snapshot warnings in exact-window output.
- Clarify user-confirmed typo correction before exact group matching.
- Document QQ cached-image export and missing-media limits.

## 2.1.0

- Preserve non-text messages in chronological exports instead of dropping them.
- Keep QQ media-part placeholders in mixed messages and add per-kind counts.
- Document the current boundary: adapters expose media markers only; no verified media extraction, playback, or transcription interface is included.
- Update adapter fixtures to cover retained media markers and counts.

## 2.0.0

- Unified local WeChat and PC QQ workflows in one assistant skill.
- Documented exact conversation matching and trailing 168-hour interval requirements.
- Added a read-only exact-window adapter for the WorkBuddy PC QQ reader alongside the WeChat adapter.
- Removed machine-specific paths, account identifiers, key-extraction recipes, and vendor decryption code from the share package.
- Clarified that trusted platform readers must be installed separately and that freshness/WAL facts may be unknown.
