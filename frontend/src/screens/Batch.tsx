import { useCallback, useEffect, useRef, useState } from 'react'
import {
  batchSummary, createBatch, decide, getBatch, getSettings, putSettings,
  type Action, type Batch as BatchT, type Settings, type Stream, type Summary,
} from '../api'
import TrackCard from '../components/TrackCard'
import { keyToAction } from '../keys'
import { usePlayer } from '../player'

const STREAM_NAMES: Record<Stream, string> = { electronic: 'Elektronika', polish: 'Polskie' }
const POLL_MS = 1500

// `active` = widoczna zakładka. Ekran zostaje zamontowany w tle, żeby przełączenie na Nurty nie gubiło porcji.
export default function Batch({ active = true }: { active?: boolean }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [stream, setStream] = useState<Stream>('electronic')
  const [batch, setBatch] = useState<BatchT | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const player = usePlayer(settings?.start_pct ?? 35)
  const playedKey = useRef<string | null>(null)

  useEffect(() => { getSettings().then(setSettings).catch((e: Error) => setError(e.message)) }, [])

  // odpytywanie, dopóki porcja się buduje
  useEffect(() => {
    if (!batch || batch.status !== 'building') return
    const t = window.setTimeout(() => {
      getBatch(batch.id).then(setBatch).catch((e: Error) => setError(e.message))
    }, POLL_MS)
    return () => window.clearTimeout(t)
  }, [batch])

  const current = batch?.items.find((i) => i.decision === null) ?? null
  const finished = !!batch && batch.status !== 'building' && batch.items.length > 0 && current === null

  // nowy utwór na karcie → od razu gra od ustalonego miejsca
  useEffect(() => {
    if (!batch || !current) return
    const key = `${batch.id}:${current.position}`
    if (playedKey.current === key) return
    playedKey.current = key
    player.playTrack(current.track.uri, current.track.duration_ms ?? 0)
  }, [batch, current, player])

  useEffect(() => {
    if (finished && batch && !summary) batchSummary(batch.id).then(setSummary).catch((e: Error) => setError(e.message))
  }, [finished, batch, summary])

  async function start() {
    if (!settings) return
    player.activate()
    setError(null)
    setSummary(null)
    setBusy(true)
    try {
      await putSettings(settings)
      const id = await createBatch(stream, stream === 'electronic' ? [settings.bpm_min, settings.bpm_max] : undefined)
      setBatch(await getBatch(id))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const act = useCallback(async (action: Action) => {
    if (!batch || !current || busy) return
    setBusy(true)
    try {
      await decide(batch.id, current.position, action) // „already” = już zapisane, idziemy dalej
      setBatch(await getBatch(batch.id))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }, [batch, current, busy])

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName) || e.metaKey || e.ctrlKey || e.altKey) return
      const a = keyToAction(e.key)
      if (!active || !a || !current) return
      e.preventDefault()
      if (a === 'take' || a === 'skip') act(a)
      else if (a === 'toggle') player.toggle()
      else player.seekBy(a === 'back20' ? -20_000 : 20_000)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [act, active, current, player])

  const taken = batch?.items.filter((i) => i.decision === 'take').length ?? 0
  const decided = batch?.items.filter((i) => i.decision !== null).length ?? 0

  return (
    <section className={(batch?.stream ?? stream) === 'polish' ? 'stream-polish' : undefined}>
      <div className="controls">
        <div className="segmented" role="radiogroup" aria-label="Nurt">
          {(Object.keys(STREAM_NAMES) as Stream[]).map((s) => (
            <button key={s} role="radio" aria-checked={stream === s} className="seg" onClick={() => setStream(s)}>
              {STREAM_NAMES[s]}
            </button>
          ))}
        </div>
        {settings && stream === 'electronic' && (
          <fieldset className="range">
            <legend>Tempo: {settings.bpm_min}–{settings.bpm_max} BPM</legend>
            <label className="sr-only" htmlFor="bpm-min">Najwolniej</label>
            <input id="bpm-min" type="range" min={100} max={150} value={settings.bpm_min}
              onChange={(e) => setSettings({ ...settings, bpm_min: Math.min(Number(e.target.value), settings.bpm_max - 1) })} />
            <label className="sr-only" htmlFor="bpm-max">Najszybciej</label>
            <input id="bpm-max" type="range" min={100} max={150} value={settings.bpm_max}
              onChange={(e) => setSettings({ ...settings, bpm_max: Math.max(Number(e.target.value), settings.bpm_min + 1) })} />
          </fieldset>
        )}
        {settings && (
          <fieldset className="range">
            <legend>Start odsłuchu: {settings.start_pct}% utworu</legend>
            <label className="sr-only" htmlFor="start-pct">Start odsłuchu</label>
            <input id="start-pct" type="range" min={0} max={60} step={5} value={settings.start_pct}
              onChange={(e) => setSettings({ ...settings, start_pct: Number(e.target.value) })} />
          </fieldset>
        )}
        <button className="btn" onClick={start} disabled={busy || !settings || batch?.status === 'building'}>
          {batch ? 'Kolejna porcja' : 'Nowa porcja'}
        </button>
      </div>

      {error && <p className="notice notice-error">{error}</p>}
      {player.error && <p className="notice">{player.error}</p>}

      {!batch && (
        <div className="intro">
          <h1>Co dziś kopiemy?</h1>
          <p className="dim">
            Porcja to 20 świeżych numerów z okolic Twoich ulubionych. Każdy gra od {settings?.start_pct ?? 35}% —
            od razu tam, gdzie zwykle coś się dzieje. <kbd>↑</kbd> bierze do playlisty, <kbd>→</kbd> przechodzi dalej.
          </p>
        </div>
      )}

      {batch && (
        <p className="statusbar small">
          {STREAM_NAMES[batch.stream]}
          {batch.stream === 'electronic' && ` · ${batch.bpm_min}–${batch.bpm_max} BPM`}
          {` · ${decided}/${batch.status === 'building' ? Math.max(20, batch.items.length) : batch.items.length} · wzięte: ${taken}`}
          {batch.status === 'building' && <span className="dim"> · szukam dalej…</span>}
        </p>
      )}
      {batch?.notes && <p className="notice small">{batch.notes}</p>}

      {batch && current && (
        <TrackCard
          key={`${batch.id}:${current.position}`}
          item={current}
          progress={player.progress}
          busy={busy}
          onTake={() => act('take')}
          onSkip={() => act('skip')}
          onToggle={player.toggle}
          onBack={() => player.seekBy(-20_000)}
          onFwd={() => player.seekBy(20_000)}
        />
      )}

      {batch && !current && batch.status === 'building' && (
        <p className="dim waiting">{batch.items.length === 0 ? 'Kopię pierwsze numery…' : 'Szukam kolejnych numerów…'}</p>
      )}

      {batch && batch.status !== 'building' && batch.items.length === 0 && (
        <div className="intro">
          <h2>Pusto</h2>
          <p>{batch.stream === 'electronic'
            ? 'Nic nie znalazłem w tym zakresie — poszerz zakres BPM.'
            : 'Nic nowego nie znalazłem. Spróbuj za kilka dni albo dodaj artystów do nurtu „Polskie”.'}</p>
        </div>
      )}

      {finished && (
        <div className="summary">
          <h2>Porcja przesłuchana</h2>
          {summary && (
            <>
              <p>Wzięte: {summary.taken}, pominięte: {summary.skipped}. Wzięte czekają na playliście „Digger · {STREAM_NAMES[batch.stream]}”.</p>
              {summary.top_sources.length > 0 && (
                <>
                  <h3>Najlepiej trafiały</h3>
                  <ul className="top-sources">
                    {summary.top_sources.map((s) => <li key={s.reason}>{s.reason} <span className="dim">({s.taken})</span></li>)}
                  </ul>
                </>
              )}
            </>
          )}
          <button className="btn" onClick={start} disabled={busy}>Kolejna porcja</button>
        </div>
      )}
    </section>
  )
}
