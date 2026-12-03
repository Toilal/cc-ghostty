declare module 'claude-code' {
  interface PluginState {
    ghostty: {
      /** Repositories the user chose to work on from a session, with when it last
       * touched each (ms since the epoch). */
      keptHere: Record<string, number>
    }
  }
}
