import { describe, expect, it } from 'vitest'
import { DEFAULT_API_BASE_URL, loadConfig, resolveApiBaseUrl } from './config'

describe('resolveApiBaseUrl', () => {
  it('falls back to the local default when unset or blank', () => {
    expect(resolveApiBaseUrl(undefined)).toBe(DEFAULT_API_BASE_URL)
    expect(resolveApiBaseUrl('   ')).toBe(DEFAULT_API_BASE_URL)
  })

  it('accepts a deployed HTTPS URL and strips trailing slashes', () => {
    expect(resolveApiBaseUrl('https://twiggy-genie-api.onrender.com/')).toBe('https://twiggy-genie-api.onrender.com')
    expect(resolveApiBaseUrl(' https://api.example.com// ')).toBe('https://api.example.com')
  })

  it('keeps ports and paths prefixes', () => {
    expect(resolveApiBaseUrl('http://localhost:9000')).toBe('http://localhost:9000')
  })

  it.each(['not a url', 'ftp://example.com', 'javascript:alert(1)', '//example.com'])('rejects %s', (bad) => {
    expect(() => resolveApiBaseUrl(bad)).toThrow(/VITE_API_BASE_URL/)
  })
})

describe('loadConfig', () => {
  it('reads the base URL from the Vite env without any source change', () => {
    const env = { VITE_API_BASE_URL: 'https://render.example.com' } as unknown as ImportMetaEnv
    expect(loadConfig(env, 'production')).toEqual({ apiBaseUrl: 'https://render.example.com', mode: 'production' })
  })
})
