import { expect, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

type Args = Parameters<TestBody>

const PANE = {
  plugin: 'grill-view',
  component: 'Pane',
  requestId: 'grill-view',
  surface: 'terminal',
  props: {
    title: 'Grilling',
    isFocused: false,
    bodyColumns: 40,
    placement: 'inline',
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

const ASK = {
  plugin: 'grill-view',
  component: 'AskUserQuestion',
  surface: 'terminal',
  props: { tool: 'AskUserQuestion', questions: [{ header: 'Q3 Storage', question: 'Where?' }] as unknown[] },
} as const

async function round($: Args[0], on: Args[1], text: string) {
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('ui.blit', () => ({ value: {} }))
  await $.tool.call({
    tool: 'mcp__grill-view__show',
    visuals: [
      { question: 'Q3', title: 'Storage layout', text },
      { question: 'Q9', title: 'Not in this dialog', text: 'other' },
    ],
  })
}

test('an inline pane gets the visual drawn above the dialog, and only the asked question', async ($, on) => {
  await round($, on, '┌──┐\n│ab│\n└──┘')
  const pane = await $.ui.mount(PANE)
  await pane.unmount()
  const ui = await $.ui.mount(ASK)

  expect((await ui.find({ type: 'Text', text: /Storage layout/ }))?.text).toBe('Q3 · Storage layout')
  expect(await ui.find({ type: 'Text', text: /Not in this dialog/ })).toBeUndefined()
  await ui.unmount()
})

test('a long visual is cut to the strip with a count of what is left', async ($, on) => {
  await round($, on, Array.from({ length: 30 }, (_, i) => `line ${i}`).join('\n'))
  const pane = await $.ui.mount(PANE)
  await pane.unmount()
  const ui = await $.ui.mount(ASK)

  expect((await ui.find({ type: 'Text', text: /more lines in the pane/ }))?.text).toMatch(/^… \d+ more lines in the pane$/)
  expect(await ui.find({ type: 'Text', text: /^line 29$/ })).toBeUndefined()
  await ui.unmount()
})

test('a docked pane leaves the dialog alone', async ($, on) => {
  await round($, on, 'box')
  const pane = await $.ui.mount({ ...PANE, props: { ...PANE.props, placement: 'dock' } })
  await pane.unmount()
  const ui = await $.ui.mount(ASK)

  expect(await ui.find({ type: 'Text', text: /Storage layout/ })).toBeUndefined()
  await ui.unmount()
})
