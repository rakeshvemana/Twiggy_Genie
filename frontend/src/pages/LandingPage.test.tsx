import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import type { AppConfig } from '../lib/config'
import { createApiClient } from '../services/api'
import {
  HEALTH,
  INFO,
  NOT_READY,
  READY,
  allHealthy,
  backendDown,
  json,
  neverResponds,
  requestUrl,
  routedFetch,
} from '../test/helpers'
import { LandingPage } from './LandingPage'

const CONFIG: AppConfig = { apiBaseUrl: 'https://api.test', mode: 'test' }

function renderPage(fetchImpl: typeof fetch, config: AppConfig = CONFIG) {
  const client = createApiClient(config.apiBaseUrl, { fetchImpl, timeoutMs: 2000 })
  return render(<LandingPage client={client} config={config} />)
}

const card = (id: 'backend' | 'database' | 'info') => screen.getByTestId(`card-${id}`)

describe('LandingPage', () => {
  it('shows a loading state and claims nothing is healthy before the backend answers', () => {
    renderPage(neverResponds())
    for (const id of ['backend', 'database', 'info'] as const) {
      expect(card(id)).toHaveAttribute('data-tone', 'loading')
    }
    expect(screen.queryByText('Operational')).not.toBeInTheDocument()
    expect(screen.queryByText('Connected')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Checking…' })).toBeDisabled()
  })

  it('shows real backend, database and metadata values when everything is up', async () => {
    renderPage(allHealthy())
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
    expect(within(card('backend')).getByText('Operational')).toBeInTheDocument()
    expect(within(card('backend')).getByText(/twiggy-genie/)).toBeInTheDocument()
    expect(card('database')).toHaveAttribute('data-tone', 'ok')
    expect(within(card('database')).getByText('Connected')).toBeInTheDocument()
    expect(within(card('info')).getByText('0.1.0')).toBeInTheDocument()
    expect(within(card('info')).getByText('development')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeEnabled()
  })

  it('displays the configured API base URL and build mode', async () => {
    renderPage(allHealthy(), { apiBaseUrl: 'https://render.example.com', mode: 'production' })
    expect(screen.getByTestId('api-base-url')).toHaveTextContent('https://render.example.com')
    expect(screen.getByTestId('frontend-mode')).toHaveTextContent('production')
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
  })

  it('sends requests to the configured base URL', async () => {
    const fetchImpl = allHealthy()
    renderPage(fetchImpl, { apiBaseUrl: 'https://render.example.com', mode: 'production' })
    await waitFor(() => { expect(fetchImpl).toHaveBeenCalledTimes(3) })
    const urls = fetchImpl.mock.calls.map(([u]) => requestUrl(u)).sort()
    expect(urls).toEqual([
      'https://render.example.com/api/v1/info',
      'https://render.example.com/health',
      'https://render.example.com/ready',
    ])
  })

  it('handles an unreachable backend gracefully', async () => {
    renderPage(backendDown())
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'error') })
    expect(within(card('backend')).getByText('Unavailable')).toBeInTheDocument()
    expect(within(card('backend')).getByText(/Could not reach the backend/)).toBeInTheDocument()
    expect(card('database')).toHaveAttribute('data-tone', 'error')
    expect(card('info')).toHaveAttribute('data-tone', 'error')
    expect(screen.getByRole('button', { name: 'Retry' })).toBeEnabled()
  })

  it('distinguishes "database unavailable" (backend up, /ready 503) from "backend down"', async () => {
    renderPage(
      routedFetch({
        '/health': () => json(HEALTH),
        '/ready': () => json(NOT_READY, 503),
        '/api/v1/info': () => json(INFO),
      }),
    )
    await waitFor(() => { expect(card('database')).toHaveAttribute('data-tone', 'warn') })
    expect(card('backend')).toHaveAttribute('data-tone', 'ok')
    expect(within(card('database')).getByText('Unavailable')).toBeInTheDocument()
    expect(within(card('database')).getByText(/cannot reach PostgreSQL/)).toBeInTheDocument()
  })

  it('treats an unexpected response body as an error, not as success', async () => {
    renderPage(
      routedFetch({
        '/health': () => json({ status: 'weird' }),
        '/ready': () => json(READY),
        '/api/v1/info': () => json(INFO),
      }),
    )
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'error') })
    expect(within(card('backend')).getByText(/Unexpected \/health response/)).toBeInTheDocument()
  })

  it('shows HTTP errors', async () => {
    renderPage(
      routedFetch({
        '/health': () => json({}, 500),
        '/ready': () => json({}, 500),
        '/api/v1/info': () => json({}, 500),
      }),
    )
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'error') })
    expect(within(card('backend')).getByText(/HTTP 500/)).toBeInTheDocument()
  })

  it('retries: failed state -> loading -> recovered state, issuing new requests', async () => {
    let up = false
    const fetchImpl = routedFetch({
      '/health': () => (up ? json(HEALTH) : Promise.reject(new TypeError('Failed to fetch'))),
      '/ready': () => (up ? json(READY) : Promise.reject(new TypeError('Failed to fetch'))),
      '/api/v1/info': () => (up ? json(INFO) : Promise.reject(new TypeError('Failed to fetch'))),
    })
    renderPage(fetchImpl)
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'error') })
    expect(fetchImpl).toHaveBeenCalledTimes(3)

    up = true
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
    expect(card('database')).toHaveAttribute('data-tone', 'ok')
    expect(card('info')).toHaveAttribute('data-tone', 'ok')
    expect(fetchImpl).toHaveBeenCalledTimes(6)
  })

  it('goes back to the loading state while a retry is in flight', async () => {
    let release: (() => void) | undefined
    let first = true
    const gate = new Promise<void>((resolve) => { release = resolve })
    const route = (body: unknown) => async () => {
      if (first) return json(body)
      await gate
      return json(body)
    }
    renderPage(routedFetch({ '/health': route(HEALTH), '/ready': route(READY), '/api/v1/info': route(INFO) }))
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
    first = false
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(card('backend')).toHaveAttribute('data-tone', 'loading')
    expect(screen.getByRole('button', { name: 'Checking…' })).toBeDisabled()
    release?.()
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
  })

  it('has accessible landmarks and a labelled status region', async () => {
    renderPage(allHealthy())
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(screen.getByRole('banner')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/any AI assistant/)
    expect(screen.getByRole('heading', { name: 'System status' })).toBeInTheDocument()
    await waitFor(() => { expect(card('backend')).toHaveAttribute('data-tone', 'ok') })
  })
})
