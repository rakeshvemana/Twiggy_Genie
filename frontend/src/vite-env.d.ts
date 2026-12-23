/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend API base URL as seen by the browser. Public: never put secrets here. */
  readonly VITE_API_BASE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
