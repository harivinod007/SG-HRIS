/// <reference types="vite/client" />

interface ImportMetaEnv {
  /**
   * Base origin for API calls. Empty in development so requests go through the vite
   * proxy on the same origin; set to an absolute origin for a built preview pointed at a
   * remote backend. See docs/CONTRACT.md §8.
   */
  readonly VITE_API_BASE?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
