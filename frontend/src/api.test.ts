import { afterEach, describe, expect, it, vi } from 'vitest'
import { createBatch, decide, logout, onDisconnected, putSettings, saveClientId } from './api'

function mockFetch(status: number, body?: unknown) {
  const f = vi.fn(async (_url: string, _init?: RequestInit) => new Response(body === undefined ? null : JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', f)
  return f
}

afterEach(() => vi.unstubAllGlobals())

describe('api', () => {
  it('decide posts action and treats 409 as already-decided', async () => {
    mockFetch(409, { detail: 'x' })
    await expect(decide(1, 0, 'take')).resolves.toBe('already')
    const f = mockFetch(204)
    await expect(decide(1, 0, 'take')).resolves.toBe('ok')
    expect(f.mock.calls[0][0]).toBe('/api/batches/1/items/0/decision')
    expect(JSON.parse(f.mock.calls[0][1]!.body as string)).toEqual({ action: 'take' })
  })

  it('saveClientId and logout send JSON', async () => {
    const f = mockFetch(204)
    await saveClientId('abc')
    await logout()
    expect([f.mock.calls[0][0], f.mock.calls[0][1]!.method, JSON.parse(f.mock.calls[0][1]!.body as string)])
      .toEqual(['/api/auth/client-id', 'PUT', { client_id: 'abc' }])
    expect([f.mock.calls[1][0], f.mock.calls[1][1]!.method, JSON.parse(f.mock.calls[1][1]!.body as string)])
      .toEqual(['/api/auth/logout', 'POST', { confirm: true }])
  })

  it('createBatch sends stream and bpm', async () => {
    const f = mockFetch(200, { id: 7 })
    await expect(createBatch('electronic', [122, 135])).resolves.toBe(7)
    expect(JSON.parse(f.mock.calls[0][1]!.body as string)).toEqual({
      stream: 'electronic', bpm_min: 122, bpm_max: 135,
    })
  })

  it('createBatch for polish sends no bpm', async () => {
    const f = mockFetch(200, { id: 8 })
    await createBatch('polish')
    expect(JSON.parse(f.mock.calls[0][1]!.body as string)).toEqual({ stream: 'polish' })
  })

  it('401 fires the disconnected event', async () => {
    const seen = vi.fn()
    const off = onDisconnected(seen)
    mockFetch(401, { detail: 'Połącz ponownie ze Spotify' })
    await expect(decide(1, 0, 'skip')).rejects.toThrow('Połącz ponownie ze Spotify')
    expect(seen).toHaveBeenCalledOnce()
    off()
  })

  it('errors carry the backend detail', async () => {
    mockFetch(422, { detail: [{ msg: 'Input should be less than or equal to 60' }] })
    await expect(putSettings({ start_pct: 80, bpm_min: 122, bpm_max: 135 })).rejects.toThrow('less than or equal to 60')
  })
})
