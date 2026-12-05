// grill-view: the pane the grilling skills (skills/grilling) draw their visuals in.
// The skill calls `show` once per round with that round's visuals and `close` when the grilling
// ends; a grill prompt opens the pane, which places it at any width because the person asked.
import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Visual } from '../types'

const PANE = 'grill-view'
const TITLE = 'Grilling'
const view = atom({ plugin: 'grill-view', key: 'view' } as const, null as { visuals: Visual[] } | null, {
  shape: 'view-2',
})
const GRILL_PROMPT = /(^|\s)\/?grill/i

type ShowInput = {
  visuals?: { question?: string; title?: string; text?: string; png?: string }[]
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'grill-view', description: 'Open the grilling visual pane' })
    await $.tool.register({
      name: 'show',
      description:
        "Replace the grilling pane with this round's visuals, one entry per question of the round. " +
        'An entry with neither `text` nor `png` shows "<question>: no visual". ' +
        '`text`: monospace Unicode (box drawing, tables, ASCII mockups). ' +
        '`png`: absolute path of a PNG on this machine; the result says whether pictures draw here.',
      inputSchema: {
        type: 'object',
        properties: {
          visuals: {
            type: 'array',
            items: {
              type: 'object',
              properties: {
                question: { type: 'string', description: 'The question number, e.g. Q3' },
                title: { type: 'string', description: 'What the visual shows' },
                text: { type: 'string' },
                png: { type: 'string' },
              },
              required: ['question', 'title'],
            },
          },
        },
        required: ['visuals'],
      },
      isDeferred: false,
    })
    await $.tool.register({
      name: 'close',
      description: 'Close the grilling pane when the grilling ends.',
      inputSchema: { type: 'object', properties: {} },
      isDeferred: false,
    })

    return next(e)
  })

  on('command.run', { command: 'grill-view' }, async $ => {
    await $.ui.open({ id: PANE, title: TITLE })

    return { text: 'Grilling pane opened.' }
  })

  // A grill prompt opens the pane: an open behind the person's own prompt is placed at any width.
  on('prompt.submit', async ($, e, next) => {
    const isGrill = GRILL_PROMPT.test(e.text) || (e.command?.name ?? '').startsWith('grill')
    if (isGrill && !e.isMeta) {
      try {
        await update($, view, () => ({ visuals: [] }))
        await $.ui.open({ id: PANE, title: TITLE })
      } catch {
        // The prompt goes on whatever the pane does.
      }
    }

    return next(e)
  })

  on('tool.run', { tool: 'mcp__grill-view__show' }, async ($, e) => {
    const input = e as unknown as ShowInput
    const visuals: Visual[] = []
    const unread: string[] = []
    for (const v of input.visuals ?? []) {
      let png: string | undefined
      if (v.png) {
        try {
          png = (await $.fs.read(v.png, { as: 'bytes' })).base64
        } catch {
          unread.push(v.png)
        }
      }
      visuals.push({ question: v.question ?? '?', title: v.title ?? '', text: v.text ?? '', png })
    }
    await update($, view, () => ({ visuals }))
    const opened = await $.ui.open({ id: PANE, title: TITLE })
    const lines = [opened.isPlaced ? 'Shown in the pane.' : 'Stored; the pane is not placed yet (/grill-view opens it).']
    if (unread.length) lines.push(`Could not read: ${unread.join(', ')}.`)

    // Whether pictures draw: re-blitting a mounted Image is denied where it draws its alt.
    const first = visuals.findIndex(v => v.png)
    const firstPng = visuals[first]?.png
    if (opened.isPlaced && firstPng) {
      await $.clock.sleep(300)
      const res = await $.ui.blit({ requestId: PANE, key: `pic-${first}`, source: { png: firstPng } })
      lines.push(res.deny ? `Pictures do not draw here (${res.deny}); send text only.` : 'Pictures draw here.')
    }

    return { result: lines.join(' ') }
  })

  on('tool.run', { tool: 'mcp__grill-view__close' }, async $ => {
    await update($, view, () => null)
    await $.ui.close({ id: PANE })

    return { result: 'Pane closed.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Image } = $.ui.resolve(e)
    const v = await read($, view)
    const cols = Math.max(20, Math.min(100, (e.viewport?.columns ?? 60) - 2))
    if (!v || v.visuals.length === 0) return <Text dimColor>Waiting for the first question…</Text>

    return (
      <Box flexDirection="column" gap={1}>
        {v.visuals.map((vis, i) => (
          <Box flexDirection="column">
            <Text bold>
              {vis.question} · {vis.title}
            </Text>
            {vis.png && (
              <Image
                key={`pic-${i}`}
                source={{ png: vis.png }}
                columns={cols}
                rows={Math.max(6, Math.round(cols / 4))}
                alt="(picture not drawable in this terminal)"
              />
            )}
            {vis.text !== '' && <Text>{vis.text}</Text>}
            {!vis.png && vis.text === '' && <Text dimColor>{vis.question}: no visual</Text>}
          </Box>
        ))}
      </Box>
    )
  })
}
