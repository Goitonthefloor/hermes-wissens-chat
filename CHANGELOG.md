# Changelog

All notable changes to this project are documented in this file.

## [1.0.0] — 2026-11-28

Initial release.

- Desktop page `/wissens-chat` with a sidebar entry ("Knowledge") and a
  command-palette command.
- Backend API (`dashboard/plugin_api.py`): `GET /list`, `GET /search?q=`,
  `GET /note?path=` — read-only over a Markdown knowledge root, path-safe
  (traversal, symlinks, null bytes and hidden files rejected).
- "Open chat on this topic" button per note: starts a new session via the
  Desktop SDK and submits the note content as context.
- Locales: English + German (`ctx.i18n` bundles).
- Knowledge root: `~/wissen` by default, overridable with `WISSENS_ROOT`.
