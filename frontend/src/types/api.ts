/** Response shapes of the backend operational endpoints (see backend/app/schemas/system.py). */
export interface HealthResponse {
  status: 'healthy'
  service: string
}

export interface ReadyResponse {
  status: 'ready'
  database: 'connected'
}

export interface NotReadyResponse {
  status: 'not_ready'
  database: 'unavailable'
}

export interface InfoResponse {
  name: string
  version: string
  environment: string
}

/** Outcome of GET /ready: the backend answered, and either the database is reachable or not. */
export type DatabaseState = 'connected' | 'unavailable'
