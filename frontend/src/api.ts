// Klient API backendu Diggera. Każda odpowiedź 401 oznacza utratę połączenia ze Spotify.

export type Stream = 'electronic' | 'polish'
export type StreamFilter = Stream | 'excluded' | 'unassigned'
export type Action = 'take' | 'skip'

export interface AuthStatus {
  connected: boolean; configured: boolean; client_id_locked: boolean; redirect_uri: string
}
export interface Playlist { id: string; name: string; tracks: number }
export interface ImportResult { artists: number; known_tracks: number }
export interface Artist {
  id: number; name: string; stream: StreamFilter | null; is_rap: number; rap_unlocked: number; profile_weight: number
}
export interface Settings { start_pct: number; bpm_min: number; bpm_max: number }
export interface Track {
  id: number; spotify_id: string; uri: string; title: string; artists: string[]; album: string | null
  label: string | null; release_date: string | null; duration_ms: number | null; cover_url: string | null
  bpm: number | null; bpm_status: 'ok' | 'missing' | 'error' | null
}
export interface BatchItem { position: number; reason: string; decision: Action | null; track: Track }
export interface Batch {
  id: number; stream: Stream; status: 'building' | 'ready' | 'failed'; notes: string
  bpm_min: number; bpm_max: number; items: BatchItem[]
}
export interface Summary { taken: number; skipped: number; top_sources: { reason: string; taken: number }[] }
export interface Device { id: string; name: string; is_active: boolean }

export class ApiFailure extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const DISCONNECTED = 'digger:disconnected'
const bus = new EventTarget()

export function onDisconnected(fn: () => void): () => void {
  bus.addEventListener(DISCONNECTED, fn)
  return () => bus.removeEventListener(DISCONNECTED, fn)
}

function detailOf(body: unknown, status: number): string {
  const d = (body as { detail?: unknown } | null)?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((e) => (e as { msg?: string }).msg ?? '').filter(Boolean).join('; ')
  return `Serwer odpowiedział błędem ${status}`
}

async function request<T>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  const res = await fetch(path, {
    method: init?.method ?? 'GET',
    headers: init?.body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: init?.body === undefined ? undefined : JSON.stringify(init.body),
  })
  const text = await res.text()
  const body = text ? JSON.parse(text) : null
  if (!res.ok) {
    if (res.status === 401) bus.dispatchEvent(new Event(DISCONNECTED))
    throw new ApiFailure(res.status, detailOf(body, res.status))
  }
  return body as T
}

export const authStatus = () => request<AuthStatus>('/api/auth/status')
export const saveClientId = (clientId: string) =>
  request<null>('/api/auth/client-id', { method: 'PUT', body: { client_id: clientId } })
export const logout = () => request<null>('/api/auth/logout', { method: 'POST', body: { confirm: true } })
export const ping = () => request<{ app: string }>('/api/ping')
export const getToken = async () => (await request<{ access_token: string }>('/api/auth/token')).access_token
export const myPlaylists = () => request<Playlist[]>('/api/playlists')
export const importProfile = (seedPlaylistId?: string) =>
  request<ImportResult>('/api/profile/import', { method: 'POST', body: { seed_playlist_id: seedPlaylistId ?? null } })
export const listArtists = (stream: StreamFilter) =>
  request<Artist[]>(`/api/artists?stream=${encodeURIComponent(stream)}`)
export const patchArtist = (id: number, body: { stream?: Exclude<StreamFilter, 'unassigned'>; rap_unlocked?: boolean }) =>
  request<Artist>(`/api/artists/${id}`, { method: 'PATCH', body })
export const getSettings = () => request<Settings>('/api/settings')
export const putSettings = (s: Settings) => request<Settings>('/api/settings', { method: 'PUT', body: s })

export async function createBatch(stream: Stream, bpm?: [number, number]): Promise<number> {
  const body: Record<string, unknown> = { stream }
  if (bpm) { body.bpm_min = bpm[0]; body.bpm_max = bpm[1] }
  return (await request<{ id: number }>('/api/batches', { method: 'POST', body })).id
}

export const getBatch = (id: number) => request<Batch>(`/api/batches/${id}`)
export const batchSummary = (id: number) => request<Summary>(`/api/batches/${id}/summary`)

export async function decide(batchId: number, pos: number, action: Action): Promise<'ok' | 'already'> {
  try {
    await request<null>(`/api/batches/${batchId}/items/${pos}/decision`, { method: 'POST', body: { action } })
    return 'ok'
  } catch (e) {
    if (e instanceof ApiFailure && e.status === 409) return 'already'
    throw e
  }
}

export const play = (deviceId: string, uri: string, positionMs: number) =>
  request<null>('/api/player/play', { method: 'POST', body: { device_id: deviceId, uri, position_ms: positionMs } })
export const devices = () => request<Device[]>('/api/player/devices')
