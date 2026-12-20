import type { BatchItem } from '../api'
import type { Progress } from '../player'

interface Props {
  item: BatchItem
  progress: Progress | null
  busy: boolean
  onTake: () => void
  onSkip: () => void
  onToggle: () => void
  onBack: () => void
  onFwd: () => void
}

function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export default function TrackCard({ item, progress, busy, onTake, onSkip, onToggle, onBack, onFwd }: Props) {
  const t = item.track
  const year = t.release_date?.slice(0, 4)
  const bpm = t.bpm_status === 'ok' && t.bpm ? `${Math.round(t.bpm)} BPM` : '? BPM'
  const meta = [t.label, year, bpm].filter(Boolean).join(' · ')
  const duration = progress?.duration || t.duration_ms || 1
  const pct = (ms: number) => `${Math.min(100, (ms / duration) * 100)}%`

  return (
    <article className="card" aria-label={`${t.artists.join(', ')} — ${t.title}`}>
      <div className="cover">
        {t.cover_url ? <img src={t.cover_url} alt="" /> : <div className="cover-empty" aria-hidden="true" />}
      </div>
      <div className="card-body">
        <p className="artists">{t.artists.join(', ')}</p>
        <h2 className="title">{t.title}</h2>
        <p className="meta">{meta}</p>
        <p className="why">{item.reason}</p>

        <div className="timeline" aria-hidden="true">
          <div className="timeline-fill" style={{ width: pct(progress?.position ?? 0) }} />
          {progress && <div className="timeline-start" style={{ left: pct(progress.startAt) }} title="Stąd zaczął się odsłuch" />}
        </div>
        <p className="clock small dim">
          {clock(progress?.position ?? 0)} / {clock(duration)}
        </p>

        <div className="transport">
          <button className="btn btn-quiet btn-small" onClick={onBack} aria-label="Cofnij 20 sekund">← 20 s</button>
          <button className="btn btn-quiet btn-small" onClick={onToggle} aria-label={progress?.paused ? 'Graj' : 'Pauza'}>
            {progress?.paused ? '▶' : '❚❚'}
          </button>
          <button className="btn btn-quiet btn-small" onClick={onFwd} aria-label="Naprzód 20 sekund">20 s →</button>
          <a className="linkish small" href={`https://open.spotify.com/track/${t.spotify_id}`} target="_blank" rel="noreferrer">
            Otwórz w Spotify
          </a>
        </div>

        <div className="decide">
          <button className="btn btn-quiet decide-skip" onClick={onSkip} disabled={busy}>
            Dalej <kbd>→</kbd>
          </button>
          <button className="btn decide-take" onClick={onTake} disabled={busy}>
            Bierz <kbd>↑</kbd>
          </button>
        </div>
      </div>
    </article>
  )
}
