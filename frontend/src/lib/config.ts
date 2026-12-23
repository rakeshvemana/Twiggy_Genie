/** Default used only for local development when VITE_API_BASE_URL is not set. */
export const DEFAULT_API_BASE_URL = 'http://localhost:8000'

/**
 * Normalise the configured backend URL: must be http(s), trailing slashes removed.
 * Throws a readable error for anything else so a bad deployment setting is obvious.
 */
export function resolveApiBaseUrl(raw: string | undefined): string {
  const value = raw?.trim() ? raw.trim() : DEFAULT_API_BASE_URL
  let url: URL
  try {
    url = new URL(value)
  } catch {
    throw new Error(`VITE_API_BASE_URL is not a valid URL: "${value}"`)
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error(`VITE_API_BASE_URL must start with http:// or https:// (got "${value}")`)
  }
  return value.replace(/\/+$/, '')
}

export interface AppConfig {
  /** Backend base URL as seen by the browser (never contains secrets). */
  apiBaseUrl: string
  /** Vite build mode: "development" | "production". */
  mode: string
}

export function loadConfig(env: ImportMetaEnv = import.meta.env, mode: string = import.meta.env.MODE): AppConfig {
  return { apiBaseUrl: resolveApiBaseUrl(env.VITE_API_BASE_URL), mode }
}
