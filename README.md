# wissens-chat

A knowledge base for Hermes Desktop: browse Markdown notes from a local
folder, search them, and open a chat about any note with the note content
pre-filled as context.

## What it does

- **Browse** — lists all `*.md` notes from a knowledge root, grouped by
  top-level folder, with a Markdown preview pane.
- **Search** — case-insensitive full-text search over the notes with
  snippets (enabled from 2 characters, up to 200).
- **Open chat on this topic** — starts a new desktop session via
  `host.newChat()` and submits the note title + content into the composer
  (`host.composer.submit`), so the chat begins with the note as context.

## Surfaces used

- Desktop SDK: `ROUTES_AREA` page (`/wissens-chat`), `SIDEBAR_NAV_AREA` entry,
  `PALETTE_AREA` command, `host` (state, newChat, composer, notify), React
  Query (`useQuery`), `ctx.i18n` locale bundles (English + German).
- Backend: `dashboard/plugin_api.py` mounted at `/api/plugins/wissens-chat`
  via `ctx.rest` — three read-only FastAPI routes:
  - `GET /list` — notes grouped by top-level folder
  - `GET /search?q=` — full-text hits with snippets
  - `GET /note?path=` — raw note content

## Installation

```
hermes plugins install wissens-chat
```

Requires Hermes >= 0.21.5. The desktop half needs the desktop app; the
Python backend loads when the plugin is in `plugins.enabled`.

## Configuration

The knowledge root defaults to `~/wissen`. Override it with the
`WISSENS_ROOT` environment variable when the gateway starts. Notes are
ordinary Markdown files; hidden files and folders (dot-prefixed) are
ignored, and the path handling rejects traversal, symlinks, null bytes and
non-`.md` targets.

## Security

Read-only backend: the API never writes, and every request path is resolved
inside the knowledge root before access (fail-closed). No network calls, no
background threads, no stored credentials, no dependencies beyond FastAPI
(provided by Hermes).

## Privacy

Both locale bundles ship inline in the desktop half; the default export
registers only UI contributions. Nothing is sent anywhere — the notes stay
on the host.

## License

MIT — see [LICENSE](LICENSE).
