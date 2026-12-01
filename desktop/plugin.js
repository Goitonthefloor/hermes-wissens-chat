/**
 * wissens-chat — knowledge base in the desktop.
 *
 * Lists Markdown notes from a knowledge folder (default ~/wissen, env
 * WISSENS_ROOT), searches them, and opens a chat per note with the note as
 * context (host.newChat + composer.submit).
 *
 * Backend: ~/.hermes/plugins/wissens-chat/dashboard/plugin_api.py
 *   /list, /search?q=, /note?path=
 *
 * Locales live in this file (Hermes evaluates plugin.js as one blob and
 * rejects imports except @hermes/plugin-sdk and react, so a sibling i18n
 * module never loads).
 *
 * i18n shape: bundles are NESTED objects (PluginLocaleBundles), resolved via
 * dotted path t('nav.label'). Flat string keys with dots are NOT expanded and
 * fall through as raw keys — keep every leaf under a real nested key.
 */
import React, { useCallback, useMemo, useRef, useState } from 'react'
import { ROUTES_AREA, SIDEBAR_NAV_AREA, PALETTE_AREA, host, useQuery, usePluginI18n, GlyphSpinner, Button, Input } from '@hermes/plugin-sdk'
import { jsx, jsxs } from 'react/jsx-runtime'

const PAGE = '/wissens-chat'
const ID = 'wissens-chat'

const en = {
  nav: { label: 'Knowledge' },
  palette: { label: 'Open knowledge base' },
  search: {
    placeholder: 'Search knowledge…',
    aria: 'Search the knowledge base'
  },
  count: (n, root) => `${n} notes · ${root}`,
  backend: {
    error: 'Knowledge backend unreachable — enable the plugin backend (gateway reload) and retry.',
    retry: 'Retry'
  },
  empty: {
    hits: 'No matches. Try a different term.',
    state: 'Pick a note on the left — or search above. “Open chat” starts a new session on that topic.'
  },
  note: {
    error: 'This note could not be loaded. It may have been moved or renamed.',
    unreadable: (p) => `Could not read note: ${p}`
  },
  chat: {
    open: 'Open chat on this topic',
    opening: 'Opening…',
    opened: (title) => `Chat opened on “${title}”`,
    draft: 'Chat opened — the message is in the input field. Press Enter to send.',
    failed: 'No session available — the message could not be placed.'
  },
  prompt: {
    body: (title, path, body, extra) =>
      `I would like to work on the topic “${title}”.\n\n` +
      `Context from the knowledge base (${path}):\n\n${body}\n\n` +
      (extra ? `(More context: ${extra}.)` : ''),
    extraChars: (n) => `another ${n} characters`
  }
}

const de = {
  nav: { label: 'Wissen' },
  palette: { label: 'Wissensdatenbank öffnen' },
  search: {
    placeholder: 'Wissen durchsuchen…',
    aria: 'Wissensdatenbank durchsuchen'
  },
  count: (n, root) => `${n} Notizen · ${root}`,
  backend: {
    error: 'Wissens-Backend nicht erreichbar — Plugin-Backend laden (Gateway-Reload), dann erneut versuchen.',
    retry: 'Erneut versuchen'
  },
  empty: {
    hits: 'Keine Treffer. Anderen Suchbegriff versuchen.',
    state: 'Links eine Notiz wählen — oder oben suchen. „Chat öffnen“ startet eine neue Session zu diesem Thema.'
  },
  note: {
    error: 'Diese Notiz konnte nicht geladen werden. Möglicherweise wurde sie verschoben oder umbenannt.',
    unreadable: (p) => `Notiz nicht lesbar: ${p}`
  },
  chat: {
    open: 'Chat zu diesem Thema öffnen',
    opening: 'Öffne…',
    opened: (title) => `Chat zu „${title}“ geöffnet`,
    draft: 'Chat geöffnet — die Nachricht liegt im Eingabefeld. Enter zum Senden.',
    failed: 'Keine Session verfügbar — die Nachricht konnte nicht platziert werden.'
  },
  prompt: {
    body: (title, path, body, extra) =>
      `Ich möchte am Thema „${title}“ arbeiten.\n\n` +
      `Kontext aus der Wissensdatenbank (${path}):\n\n${body}\n\n` +
      (extra ? `(Weiterer Kontext: ${extra}.)` : ''),
    extraChars: (n) => `noch ${n} Zeichen`
  }
}

const WISSENS_CHAT_LOCALES = { en, de }

/* ---------- Mini-Markdown renderer (structured text nodes, no raw HTML) ---------- */

function Inline({ text }) {
  // `code`, **bold** and [link](url) — text nodes only.
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/g)
  return jsx(React.Fragment, {
    children: parts.map((p, i) => {
      if (!p) return null
      if (p.startsWith('`') && p.endsWith('`'))
        return jsx('code', { key: i, className: 'rounded bg-(--ui-bg-secondary) px-1 py-0.5 text-xs', children: p.slice(1, -1) })
      if (p.startsWith('**') && p.endsWith('**'))
        return jsx('strong', { key: i, children: p.slice(2, -2) })
      const m = p.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
      if (m)
        return jsx('a', { key: i, href: m[2], target: '_blank', rel: 'noreferrer', className: 'text-(--ui-accent) hover:underline', children: m[1] })
      return p
    })
  })
}

function Markdown({ content }) {
  const nodes = useMemo(() => {
    const out = []
    const lines = (content || '').split('\n')
    let i = 0
    let list = null
    let inCode = false
    let codeBuf = []
    const flushList = () => {
      if (list) {
        out.push(jsx('ul', { key: `ul${out.length}`, className: 'my-1 list-disc space-y-0.5 pl-5 text-sm', children: list.map((li, j) => jsx('li', { key: j, children: jsx(Inline, { text: li }) })) }))
        list = null
      }
    }
    for (; i < lines.length; i++) {
      const line = lines[i]
      if (line.trimStart().startsWith('```')) {
        if (!inCode) { flushList(); inCode = true; codeBuf = [] }
        else {
          inCode = false
          out.push(jsx('pre', { key: `c${out.length}`, className: 'my-1 overflow-x-auto rounded border border-(--ui-stroke-secondary) bg-(--ui-bg-secondary) p-2 text-xs', children: codeBuf.join('\n') }))
        }
        continue
      }
      if (inCode) { codeBuf.push(line); continue }
      const h = line.match(/^(#{1,3})\s+(.+)$/)
      if (h) {
        flushList()
        const lvl = h[1].length
        out.push(jsx(`h${lvl}`, { key: `h${out.length}`, className: `${lvl === 1 ? 'text-lg' : lvl === 2 ? 'text-base' : 'text-sm'} font-semibold ${lvl === 1 ? 'mt-2' : 'mt-4'} mb-1`, children: jsx(Inline, { text: h[2] }) }))
        continue
      }
      if (/^\s*[-*]\s+/.test(line)) {
        if (!list) list = []
        list.push(line.replace(/^\s*[-*]\s+/, ''))
        continue
      }
      if (/^\s*$/.test(line)) { flushList(); continue }
      flushList()
      out.push(jsx('p', { key: `p${out.length}`, className: 'my-1 text-sm leading-relaxed text-(--ui-text-secondary)', children: jsx(Inline, { text: line }) }))
    }
    flushList()
    return out
  }, [content])
  return jsx('div', { className: 'space-y-0.5', children: nodes })
}

/* ---------- Main UI ---------- */

function Workspace({ ctx }) {
  const t = usePluginI18n(ID)
  const [active, setActive] = useState(null)
  const [q, setQ] = useState('')
  const [search, setSearch] = useState('')
  const [opening, setOpening] = useState(false)
  const openingRef = useRef(false)

  const list = useQuery({
    queryKey: [ID, 'list'],
    queryFn: () => ctx.rest('/list'),
    staleTime: 15000
  })

  const note = useQuery({
    queryKey: [ID, 'note', active],
    queryFn: () => ctx.rest(`/note?path=${encodeURIComponent(active)}`),
    enabled: !!active
  })

  const results = useQuery({
    queryKey: [ID, 'search', search],
    queryFn: () => ctx.rest(`/search?q=${encodeURIComponent(search)}`),
    enabled: search.length > 1
  })

  const flat = useMemo(() => {
    const g = list.data?.groups || {}
    const arr = []
    for (const [group, items] of Object.entries(g)) arr.push({ group, items })
    return arr
  }, [list.data])

  const shownHits = useMemo(() => results.data?.hits || [], [results.data])

  const openChat = useCallback(async (path) => {
    if (openingRef.current) return
    openingRef.current = true
    setOpening(true)
    try {
      let data
      try { data = await ctx.rest(`/note?path=${encodeURIComponent(path)}`) }
      catch { host.notify({ kind: 'error', message: t('note.unreadable', path) }); return }
      const body = data.content || ''
      const extra = body.length > 6000 ? t('prompt.extraChars', body.length - 6000) : ''
      const prompt = t('prompt.body', data.title || path, path, body.slice(0, 6000), extra)
      const before = host.state.focusedSessionId?.get?.() ?? null
      await host.newChat()
      // wait for the new focused session (max ~3s)
      let sid = before
      const t0 = Date.now()
      while ((host.state.focusedSessionId?.get?.() === before || !host.state.focusedSessionId?.get?.()) && Date.now() - t0 < 3000) {
        await new Promise(r => setTimeout(r, 60))
        sid = host.state.focusedSessionId?.get?.() ?? null
      }
      const ok = sid ? host.composer.submit(sid, prompt) : false
      if (ok) host.notify({ kind: 'success', message: t('chat.opened', data.title || path) })
      else if (sid) {
        await host.composer.setDraft(sid, prompt)
        host.notify({ kind: 'info', message: t('chat.draft') })
      } else {
        host.notify({ kind: 'warning', message: t('chat.failed') })
      }
    } finally {
      openingRef.current = false
      setOpening(false)
    }
  }, [ctx])

  const items = search.length > 1 ? shownHits.map(h => ({ path: h.path, title: h.title, snippet: h.snippet })) : null

  return jsxs('div', {
    className: 'flex h-full min-h-0 flex-col',
    children: [
      // Header
      jsxs('div', {
        className: 'flex shrink-0 items-center gap-2 border-b border-(--ui-stroke-secondary) p-2',
        children: [
          jsx(Input, {
            value: q,
            onChange: e => { const v = e.target.value; setQ(v); setSearch(v) },
            placeholder: t('search.placeholder'),
            'aria-label': t('search.aria'),
            className: 'w-56'
          }),
          jsx('span', {
            className: 'text-xs text-(--ui-text-tertiary)',
            children: list.data ? t('count', list.data.count, list.data.root) : ''
          })
        ]
      }),
      // Content: list left, preview right
      jsxs('div', {
        className: 'flex min-h-0 flex-1',
        children: [
          // Left column
          jsxs('aside', {
            className: 'flex w-64 shrink-0 flex-col overflow-y-auto border-r border-(--ui-stroke-secondary)',
            children: [
              list.isLoading
                ? jsx('div', { className: 'flex flex-1 items-center justify-center p-4', children: jsx(GlyphSpinner, {}) })
                : list.isError
                  ? jsxs('div', { className: 'p-3 text-xs text-(--ui-danger)', children: [t('backend.error'), ' '] })
                  : items === null
                    ? jsx('div', { className: 'flex-1 space-y-3 p-2', children: flat.map(g => jsxs('div', {
                        key: g.group,
                        children: [
                          jsx('div', { className: 'px-1 py-1 text-[0.6875rem] font-medium uppercase tracking-wide text-(--ui-text-quaternary)', children: g.group }),
                          jsxs('div', { className: 'space-y-0.5', children: g.items.map(n => jsx('button', {
                            key: n.path,
                            type: 'button',
                            onClick: () => setActive(n.path),
                            title: n.path,
                            'aria-label': n.title || n.path,
                            className: `block w-full rounded px-2 py-1.5 text-left transition-colors hover:bg-(--ui-bg-secondary) ${active === n.path ? 'bg-(--ui-bg-secondary)' : ''}`,
                            children: [
                              jsx('div', { className: 'truncate text-sm', children: n.title }),
                              jsx('div', { className: 'truncate text-xs text-(--ui-text-tertiary)', children: n.path })
                            ]
                          })) })
                        ]
                      })) })
                    : shownHits.length === 0
                      ? jsx('div', { className: 'p-3 text-xs text-(--ui-text-tertiary)', children: t('empty.hits') })
                      : jsx('div', { className: 'space-y-0.5 p-2', children: items.map(h => jsx('button', {
                          key: h.path,
                          type: 'button',
                          onClick: () => setActive(h.path),
                          title: h.path,
                          'aria-label': h.title || h.path,
                          className: 'block w-full rounded px-2 py-1.5 text-left hover:bg-(--ui-bg-secondary)',
                          children: [
                            jsx('div', { className: 'truncate text-sm', children: h.title }),
                            jsx('div', { className: 'truncate text-xs text-(--ui-text-tertiary)', children: h.snippet })
                          ]
                        })) })
            ]
          }),
          // Right side
          jsx('main', {
            className: 'flex min-h-0 min-w-0 flex-1 flex-col',
            children: !active
              ? jsx('div', { className: 'flex flex-1 items-center justify-center p-6 text-sm text-(--ui-text-tertiary)', children: t('empty.state') })
              : jsxs('div', {
                  className: 'flex min-h-0 flex-1 flex-col',
                  children: [
                    jsxs('div', {
                      className: 'flex shrink-0 items-center gap-2 border-b border-(--ui-stroke-secondary) p-2',
                      children: [
                        jsx('span', { className: 'min-w-0 flex-1 truncate text-sm font-medium', children: note.data?.title || active }),
                        jsx(Button, {
                          size: 'sm',
                          disabled: opening,
                          onClick: () => openChat(active),
                          children: opening ? t('chat.opening') : t('chat.open')
                        })
                      ]
                    }),
                    note.isLoading
                      ? jsx('div', { className: 'flex flex-1 items-center justify-center', children: jsx(GlyphSpinner, {}) })
                      : note.isError
                        ? jsx('div', { className: 'p-4 text-sm text-(--ui-danger)', children: t('note.error') })
                        : jsx('div', {
                            className: 'min-h-0 flex-1 overflow-y-auto p-3',
                            children: jsx(Markdown, { content: note.data?.content || '' })
                          })
                  ]
                })
          })
        ]
      })
    ]
  })
}

export default {
  id: ID,
  name: 'Knowledge Chat',
  register(ctx) {
    ctx.i18n.register(WISSENS_CHAT_LOCALES)
    let removeLabels
    const registerLabels = () => {
      removeLabels?.()
      const t = ctx.i18n.t
      removeLabels = ctx.registerMany([
        { id: 'nav', area: SIDEBAR_NAV_AREA, data: { path: PAGE, label: t('nav.label'), codicon: 'book' } },
        { id: 'open', area: PALETTE_AREA, data: {
          id: `${ID}.open`,
          label: t('palette.label'),
          keywords: ['wissen', 'knowledge', 'notizen', 'doku', 'wiki', 'notes'],
          run: () => host.navigate(PAGE)
        } }
      ])
    }
    ctx.register({
      id: 'page',
      area: ROUTES_AREA,
      data: { path: PAGE },
      render: () => jsx(Workspace, { ctx })
    })
    registerLabels()
    ctx.i18n.onLocaleChange(registerLabels)
  }
}
