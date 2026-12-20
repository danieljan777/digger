import { useEffect, useState } from 'react'
import { importProfile, myPlaylists, type ImportResult, type Playlist } from '../api'

export default function Onboarding({ onDone }: { onDone: () => void }) {
  const [playlists, setPlaylists] = useState<Playlist[] | null>(null)
  const [seed, setSeed] = useState<string>('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<ImportResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    myPlaylists().then(setPlaylists).catch((e: Error) => setError(e.message))
  }, [])

  async function run() {
    setBusy(true)
    setError(null)
    try {
      setResult(await importProfile(seed || undefined))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (result) {
    return (
      <section>
        <h1>Gust zaimportowany</h1>
        <p>
          {result.artists} artystów i {result.known_tracks} znanych utworów. Znanych utworów Digger nigdy nie podsunie.
          Sprawdź jeszcze, czy artyści trafili do właściwych nurtów.
        </p>
        <button className="btn" onClick={onDone}>Sprawdź nurty</button>
      </section>
    )
  }

  return (
    <section className="onboarding">
      <div>
        <h1>Skąd mam znać Twój gust?</h1>
        <p className="dim">
          Biorę Twoich topowych artystów i utwory, polubione i ostatnio słuchane. Możesz dodać jedną playlistę,
          która liczy się podwójnie — najlepiej tę z ulubionymi z tego roku.
        </p>
        <h3>Dodatkowa playlista-nasiono (opcjonalnie)</h3>
        {playlists === null && !error && <p className="dim">Wczytuję Twoje playlisty…</p>}
        {playlists && (
          <ul className="playlist-list">
            <li>
              <label>
                <input type="radio" name="seed" checked={seed === ''} onChange={() => setSeed('')} />
                Bez playlisty-nasiona
              </label>
            </li>
            {playlists.map((p) => (
              <li key={p.id}>
                <label>
                  <input type="radio" name="seed" checked={seed === p.id} onChange={() => setSeed(p.id)} />
                  {p.name}
                  <span className="count">{p.tracks}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="notice notice-error">{error}</p>}
        <button className="btn" onClick={run} disabled={busy}>
          {busy ? 'Importuję gust…' : 'Importuj gust'}
        </button>
      </div>
      <aside className="aside small">
        <p>
          Playlisty tworzone przez Spotify (np. Twoje ulubione utwory w 2026 roku) trzeba najpierw skopiować do własnej
          playlisty: zaznacz wszystko → Dodaj do playlisty.
        </p>
        <p className="dim">Spotify nie udostępnia aplikacjom zawartości swoich playlist, tylko Twoich własnych.</p>
      </aside>
    </section>
  )
}
