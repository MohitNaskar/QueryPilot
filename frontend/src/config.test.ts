import { describe, it, expect, afterEach } from 'vitest'

describe('demoControlsEnabled', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.resetModules()
  })

  it('is false when VITE_DEMO_CONTROLS is not set', async () => {
    vi.resetModules()
    vi.stubEnv('VITE_DEMO_CONTROLS', '')
    const { demoControlsEnabled } = await import('./config')
    expect(demoControlsEnabled).toBe(false)
  })

  it('is false when VITE_DEMO_CONTROLS is "false"', async () => {
    vi.resetModules()
    vi.stubEnv('VITE_DEMO_CONTROLS', 'false')
    const { demoControlsEnabled } = await import('./config')
    expect(demoControlsEnabled).toBe(false)
  })

  it('is true when VITE_DEMO_CONTROLS is "true"', async () => {
    vi.resetModules()
    vi.stubEnv('VITE_DEMO_CONTROLS', 'true')
    const { demoControlsEnabled } = await import('./config')
    expect(demoControlsEnabled).toBe(true)
  })
})
