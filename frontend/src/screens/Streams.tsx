import { useCallback, useEffect, useState } from 'react'
import { listArtists, patchArtist, type Artist, type StreamFilter } from '../api'

const COLUMNS: { key: StreamFilter; title: string; empty: string }[] = [
  { key: 'electronic', title: 'Elektronika', empty: 'Nikogo tu jeszcze nie ma.' },
  { key: 'polish', title: 'Polskie', empty: 'Nikogo tu jeszcze nie ma.' },
  { key: 'unassigned', title: 'Do przypisania', empty: 'Wszyscy mają nurt.' },
  { key: 'excluded', title: 'Wykluczeni', empty: 'Nikogo nie wykluczono.' },
]
const TARGETS: { key: Exclude<StreamFilter, 'unassigned'>; label: string }[] = [
  { key: 'electronic', label: 'Elektronika' },
  { key: 'polish', label: 'Polskie' },
  { key: 'excluded', label: 'Wyklucz' },
]

export default function Streams() {
  const [data, setData] = useState<Record<string, Artist[]>>({})
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const lists = await Promise.all(COLUMNS.map((c) => listArtists(c.key)))
      setData(Object.fromEntries(COLUMNS.map((c, i) => [c.key, lists[i]])))
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => { load() }, [load])

  async function change(a: Artist, body: Parameters<typeof patchArtist>[1]) {
    try {
      await patchArtist(a.id, body)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const maxWeight = Math.max(1, ...Object.values(data).flat().map((a) => a.profile_weight))

  return (
    <section>
      <h1>Nurty</h1>
      <p className="dim">
        Z „Elektroniki” i „Polskich” biorę nasiona do szukania. Artysta przeniesiony ręcznie zostaje tam, gdzie go
        położysz, także po kolejnym imporcie.
      </p>
      {error && <p className="notice notice-error">{error}</p>}
      <div className="columns">
        {COLUMNS.map((col) => {
          const artists = data[col.key] ?? []
          return (
            <div key={col.key} className={`column col-${col.key}`}>
              <h3>{col.title} <span>{artists.length}</span></h3>
              {artists.length === 0 && <p className="empty">{col.empty}</p>}
              <ul className="artist-list">
                {artists.map((a) => (
                  <li key={a.id} className="artist">
                    <div className="artist-name">
                      <span>{a.name}</span>
                      <select
                        aria-label={`Przenieś: ${a.name}`}
                        value=""
                        onChange={(e) => change(a, { stream: e.target.value as Exclude<StreamFilter, 'unassigned'> })}
                      >
                        <option value="" disabled>przenieś…</option>
                        {TARGETS.filter((t) => t.key !== col.key).map((t) => (
                          <option key={t.key} value={t.key}>{t.label}</option>
                        ))}
                      </select>
                    </div>
                    {a.is_rap === 1 && col.key === 'polish' && (
                      <div className="artist-name">
                        <span className="tag">
                          {a.rap_unlocked ? 'rap — odblokowany' : 'rap — nie podsuwa podobnych'}
                        </span>
                        <button className="linkish small" onClick={() => change(a, { rap_unlocked: !a.rap_unlocked })}>
                          {a.rap_unlocked ? 'Zablokuj' : 'Odblokuj'}
                        </button>
                      </div>
                    )}
                    {a.profile_weight > 0 && (
                      <div className="weight" style={{ width: `${(a.profile_weight / maxWeight) * 100}%` }} />
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )
        })}
      </div>
    </section>
  )
}
