import { useCallback, useEffect, useRef, useState } from 'react'
import { devices, getToken, play, type Device } from './api'

const SDK_URL = 'https://sdk.scdn.co/spotify-player.js'
export const PLAYER_UNAVAILABLE =
  'Odtwarzanie w przeglądarce niedostępne (wymaga Premium i przeglądarki z obsługą DRM). ' +
  'Użyj „Otwórz w Spotify” albo odtwarzaj na innym urządzeniu.'
const NO_DEVICE = 'Nie widzę żadnego urządzenia Spotify. Otwórz Spotify na telefonie albo komputerze i spróbuj jeszcze raz.'

/** Od którego miejsca słuchać: startPct utworu, ale tak, żeby zostało ≥ 30 s do końca. */
export function startPositionMs(durationMs: number, startPct: number): number {
  const wanted = Math.floor((durationMs * startPct) / 100)
  return Math.max(0, Math.min(wanted, durationMs - 30_000))
}

/** Zapasowe urządzenie: najpierw aktywne, potem pierwsze z listy. */
export function pickDevice(list: Device[]): Device | null {
  return list.find((d) => d.is_active) ?? list[0] ?? null
}

export interface Progress { position: number; duration: number; paused: boolean; startAt: number }

let sdkPromise: Promise<void> | null = null
function loadSdk(): Promise<void> {
  if (window.Spotify) return Promise.resolve()
  sdkPromise ??= new Promise((resolve, reject) => {
    window.onSpotifyWebPlaybackSDKReady = () => resolve()
    const s = document.createElement('script')
    s.src = SDK_URL
    s.async = true
    s.onerror = () => reject(new Error('Nie udało się wczytać odtwarzacza Spotify'))
    document.body.appendChild(s)
  })
  return sdkPromise
}

export function usePlayer(startPct: number) {
  const [deviceId, setDeviceId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [progress, setProgress] = useState<Progress | null>(null)
  const player = useRef<Spotify.Player | null>(null)
  const startAt = useRef(0)

  useEffect(() => {
    let cancelled = false
    loadSdk()
      .then(() => {
        if (cancelled || !window.Spotify) return
        const p = new window.Spotify.Player({
          name: 'Digger',
          // token pobierany przy każdym wywołaniu — backend sam go odświeża
          getOAuthToken: (cb) => { getToken().then(cb).catch(() => setError(PLAYER_UNAVAILABLE)) },
          volume: 0.8,
        })
        p.addListener('ready', ({ device_id }) => { setDeviceId(device_id); setError(null) })
        p.addListener('not_ready', () => setDeviceId(null))
        for (const ev of ['initialization_error', 'authentication_error', 'account_error'] as const) {
          p.addListener(ev, () => { setDeviceId(null); setError(PLAYER_UNAVAILABLE) })
        }
        p.addListener('player_state_changed', (s) => {
          if (s) setProgress({ position: s.position, duration: s.duration, paused: s.paused, startAt: startAt.current })
        })
        p.connect()
        player.current = p
      })
      .catch(() => setError(PLAYER_UNAVAILABLE))
    return () => { cancelled = true; player.current?.disconnect(); player.current = null }
  }, [])

  // pasek postępu: SDK nie wysyła zdarzeń w trakcie grania, więc odpytujemy co pół sekundy
  useEffect(() => {
    if (!deviceId) return
    const t = window.setInterval(async () => {
      const s = await player.current?.getCurrentState()
      if (s) setProgress({ position: s.position, duration: s.duration, paused: s.paused, startAt: startAt.current })
    }, 500)
    return () => window.clearInterval(t)
  }, [deviceId])

  /** Wywołaj w obsłudze kliknięcia — przeglądarki odblokowują dźwięk tylko po geście użytkownika. */
  const activate = useCallback(() => { player.current?.activateElement().catch(() => undefined) }, [])

  const playTrack = useCallback(async (uri: string, durationMs: number) => {
    const pos = startPositionMs(durationMs, startPct)
    startAt.current = pos
    setProgress({ position: pos, duration: durationMs, paused: false, startAt: pos })
    let target = deviceId
    if (!target) {
      const d = pickDevice(await devices())
      if (!d) { setError(NO_DEVICE); return }
      target = d.id
    }
    try {
      await play(target, uri, pos)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [deviceId, startPct])

  const toggle = useCallback(() => { player.current?.togglePlay() }, [])

  const seekBy = useCallback(async (ms: number) => {
    const p = player.current
    const s = await p?.getCurrentState()
    if (p && s) await p.seek(Math.max(0, Math.min(s.duration - 1000, s.position + ms)))
  }, [])

  return { deviceId, error, progress, activate, playTrack, toggle, seekBy }
}
