export type Visual = { question: string; title: string; text: string; png?: string }
export type View = { visuals: Visual[] }

declare module 'claude-code' {
  interface PluginState {
    'grill-view': { view: Shaped<View | null> }
  }
}
