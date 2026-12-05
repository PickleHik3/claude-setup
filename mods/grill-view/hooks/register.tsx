// grill-view: the pane the grilling skills (skills/grilling) draw their visuals in.
// The skill calls `show` once per round with that round's visuals and `close` when the grilling
// ends; a grill prompt opens the pane, which places it at any width because the person asked.
import { atom, read, update } from 'claude-code'
import type { EngineInterface as Api, Register } from 'claude-code'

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

// Above the question dialog the terminal draws 12 rows, a line counting one more per 40 columns.
const STRIP_ROWS = 12
const rowsOf = (line: string) => 1 + Math.floor(Math.max(0, [...line].length - 1) / 40)
// Where each surface seated the pane, from its last draw.
const placement = new Map<string, string>()

// Claude Code refuses a PNG sent as bytes past 2 MiB, and the whole render with it.
const BYTES_MAX = 2_000_000
const SHRINK_WIDTHS = [1600, 1200, 900, 600, 400]

/** The picture as base64, shrunk with ImageMagick into the temp folder when it is over BYTES_MAX. */
async function pictureBytes($: Api, path: string): Promise<{ base64: string } | { problem: string }> {
  try {
    const st = await $.fs.stat(path)
    let src = path
    if (st.size > BYTES_MAX) {
      const tmp = (await $.env.get('TMPDIR')) ?? '/tmp'
      const tag = `${hash(path)}-${st.size}-${Math.round(st.mtimeMs)}`
      src = ''
      for (const w of SHRINK_WIDTHS) {
        // Copies are named by the source's path, size and time, so a picture shown again reuses
        // its copy, and one saved again at the same path gets a new one.
        const out = `${tmp}/grill-view-${tag}-w${w}.png`
        const made = await sizeOf($, out)
        if (made === undefined) {
          const run = await $.process.run(['magick', path, '-resize', `${w}x${w}>`, out])
          if (run.exitCode !== 0) break
        }
        if ((made ?? (await sizeOf($, out)) ?? Infinity) <= BYTES_MAX) {
          src = out
          break
        }
        await $.process.run(['rm', '-f', '--', out])
      }
      if (!src) return { problem: 'over 2 MB and ImageMagick could not shrink it' }
    }

    return { base64: (await $.fs.read(src, { as: 'bytes' })).base64 }
  } catch (err) {
    return { problem: `unreadable (${String(err)})` }
  }
}

async function sizeOf($: Api, path: string): Promise<number | undefined> {
  try {
    return (await $.fs.stat(path)).size
  } catch {
    return undefined
  }
}

function hash(text: string): string {
  let h = 5381
  for (let i = 0; i < text.length; i++) h = ((h << 5) + h + text.charCodeAt(i)) >>> 0
  return h.toString(36)
}

/** Inside herdr-core, Claude Code's startup image check fails: say how to turn pictures on. */
async function hcHint($: Api): Promise<string> {
  const inHc = (await $.env.get('HC_TERMINAL_SOCKET')) ?? (await $.env.get('HC_TERMINAL_ID'))
  const forced = await $.env.get('CLAUDE_CODE_FORCE_TERMINAL_IMAGES')
  return inHc && !forced
    ? ' This session runs inside herdr-core without CLAUDE_CODE_FORCE_TERMINAL_IMAGES=1; a Claude Code started from a new hc shell has it.'
    : ''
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
    const problems: string[] = []
    for (const v of input.visuals ?? []) {
      let png: string | undefined
      if (v.png) {
        const got = await pictureBytes($, v.png)
        if ('base64' in got) png = got.base64
        else problems.push(`${v.png}: ${got.problem}`)
      }
      visuals.push({ question: v.question ?? '?', title: v.title ?? '', text: v.text ?? '', png })
    }
    await update($, view, () => ({ visuals }))
    const opened = await $.ui.open({ id: PANE, title: TITLE })
    if (!opened.isPlaced) return { result: 'Not shown: the pane is not placed yet (/grill-view opens it).' }
    const lines = ['Shown in the pane.']
    if (problems.length) lines.push(`Pictures left out: ${problems.join('; ')}.`)

    // Whether pictures draw: re-blitting a mounted Image is denied where it draws its alt.
    // (A byte source is sent again whenever its box changes, so a resize needs nothing here.)
    const first = visuals.findIndex(v => v.png)
    const firstPng = visuals[first]?.png
    if (firstPng) {
      await $.clock.sleep(300)
      const res = await $.ui.blit({ requestId: PANE, key: `pic-${first}`, source: { png: firstPng } })
      if (!res.deny) lines.push('Pictures draw here.')
      else if (/alt/i.test(res.deny)) lines.push(`Pictures not shown: they do not draw here, so don't say a picture was shown; send text only.${await hcHint($)}`)
      else lines.push(`Picture state unknown (${res.deny}).`)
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
    placement.set(e.surface, e.props.placement)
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

  // A pane seated inline above the prompt is covered by the question dialog, so the visuals of
  // the questions in the dialog are drawn above it too, in the rows the terminal allows there.
  on('ui.render', { component: 'AskUserQuestion' }, async ($, e, next) => {
    if (placement.get(e.surface) === 'dock') return next(e)
    const v = await read($, view)
    const asked = new Set(
      (e.props.questions as { header?: string }[]).map(q => /^Q\d+/.exec(q.header ?? '')?.[0]).filter(Boolean),
    )
    const shown = (v?.visuals ?? []).filter(vis => asked.has(vis.question) && (vis.text !== '' || vis.png))
    if (shown.length === 0) return next(e)

    const lines: { text: string; bold?: boolean; dim?: boolean }[] = []
    for (const vis of shown) {
      lines.push({ text: `${vis.question} · ${vis.title}`, bold: true })
      if (vis.png && vis.text === '') lines.push({ text: '(picture in the pane)', dim: true })
      for (const line of vis.text.split('\n')) lines.push({ text: line })
    }
    const fitted: typeof lines = []
    let rows = 0
    for (const [i, line] of lines.entries()) {
      const cost = rowsOf(line.text)
      const reserve = i < lines.length - 1 ? 1 : 0
      if (rows + cost + reserve > STRIP_ROWS) {
        fitted.push({ text: `… ${lines.length - i} more lines in the pane`, dim: true })
        break
      }
      fitted.push(line)
      rows += cost
    }
    const { Box, Text } = $.ui.resolve(e)

    return (
      <Box flexDirection="column">
        {fitted.map(line => (
          <Text bold={line.bold} dimColor={line.dim}>
            {line.text === '' ? ' ' : line.text}
          </Text>
        ))}
        {await next(e)}
      </Box>
    )
  })
}
