/** Shared fetch wrapper for all real service implementations. */

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? 'http://localhost:8000'

export class ApiError extends Error {
  status: number
  detail: string
  body: Record<string, unknown>

  constructor(status: number, detail: string, body: Record<string, unknown> = {}) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    this.body = body
  }
}

async function req(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  return fetch(`${BASE}${path}`, {
    method,
    credentials: 'include',
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
}

async function parseError(res: Response): Promise<ApiError> {
  const body = await res.json().catch(() => ({})) as Record<string, unknown>
  if (res.status === 429) {
    return new ApiError(res.status, 'Too many attempts — please try again in a minute.', body)
  }
  const detail = typeof body.detail === 'string' ? body.detail : res.statusText
  return new ApiError(res.status, detail, body)
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw await parseError(res)
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

/** On a 401 from any non-auth request, trigger an immediate session refresh. */
function maybeExpired(err: unknown): void {
  if (err instanceof ApiError && err.status === 401) {
    window.dispatchEvent(new CustomEvent('auth:expired'))
  }
}

export const api = {
  async get<T>(path: string): Promise<T> {
    const res = await req('GET', path)
    const result = await json<T>(res).catch((err) => { maybeExpired(err); throw err })
    return result
  },

  async getOrNull<T>(path: string): Promise<T | null> {
    const res = await req('GET', path)
    if (res.status === 401 || res.status === 403) return null
    return json<T>(res)
  },

  async post<T>(path: string, body?: unknown): Promise<T> {
    const res = await req('POST', path, body)
    const result = await json<T>(res).catch((err) => { maybeExpired(err); throw err })
    return result
  },

  /** POST that returns null on 401/403 instead of throwing. Used for silent token refresh. */
  async postOrNull<T>(path: string, body?: unknown): Promise<T | null> {
    const res = await req('POST', path, body)
    if (res.status === 401 || res.status === 403) return null
    return json<T>(res)
  },

  async patch<T>(path: string, body?: unknown): Promise<T> {
    const res = await req('PATCH', path, body)
    const result = await json<T>(res).catch((err) => { maybeExpired(err); throw err })
    return result
  },
}
