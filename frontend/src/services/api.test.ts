import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ApiError } from './api'

// Minimal stub so api.ts can be imported without a real DOM/window
const mockFetch = vi.fn()
vi.stubGlobal('fetch', mockFetch)

function makeResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 429 ? 'Too Many Requests' : 'Error',
    json: () => Promise.resolve(body),
    headers: new Headers(),
  } as unknown as Response
}

describe('api — error handling', () => {
  beforeEach(() => {
    mockFetch.mockReset()
  })

  it('throws ApiError with friendly 429 message', async () => {
    mockFetch.mockResolvedValue(makeResponse(429, { detail: 'rate limited' }))
    const { api } = await import('./api')
    await expect(api.get('/test')).rejects.toMatchObject({
      status: 429,
      detail: 'Too many attempts — please try again in a minute.',
    })
  })

  it('throws ApiError with server detail on other 4xx', async () => {
    mockFetch.mockResolvedValue(makeResponse(403, { detail: 'Forbidden' }))
    const { api } = await import('./api')
    await expect(api.get('/test')).rejects.toMatchObject({
      status: 403,
      detail: 'Forbidden',
    })
  })

  it('ApiError is instanceof ApiError and Error', () => {
    const err = new ApiError(429, 'Too many attempts — please try again in a minute.')
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toBeInstanceOf(Error)
    expect(err.name).toBe('ApiError')
    expect(err.status).toBe(429)
  })
})
