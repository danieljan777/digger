import { useState, type FormEvent } from 'react'
import { saveClientId } from '../api'

// Pierwsze uruchomienie: bez Client ID aplikacji Spotify nie da się nawet zalogować.
export default function Setup({ redirectUri, onDone, onCancel }:
  { redirectUri: string; onDone: () => void; onCancel?: () => void }) {
  const [clientId, setClientId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function save(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await saveClientId(clientId)
      onDone()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="connect">
      <h1>Digger</h1>
      <p>Zanim się zalogujesz, Digger potrzebuje Client ID aplikacji Spotify. Robisz to tylko raz.</p>
      <p>
        Masz Client ID od osoby, od której dostałeś Diggera? Wklej je niżej. Ta osoba musi też dopisać Twój e-mail
        ze Spotify w User Management swojej aplikacji.
      </p>
      <details>
        <summary>Nie mam Client ID, założę własną aplikację</summary>
        <ol>
          <li>Otwórz <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">developer.spotify.com/dashboard</a> i wybierz „Create app”.</li>
          <li>W polu Redirect URI wpisz dokładnie: <code>{redirectUri}</code></li>
          <li>Zaznacz „Web API” i „Web Playback SDK”, zapisz i skopiuj Client ID z ustawień aplikacji.</li>
        </ol>
      </details>
      <form onSubmit={save} className="clientid">
        <label htmlFor="clientid">Client ID</label>
        <input id="clientid" value={clientId} onChange={(e) => setClientId(e.target.value)}
          autoComplete="off" spellCheck={false} />
        <button className="btn" disabled={busy || !clientId.trim()}>Zapisz</button>
        {onCancel && <button type="button" className="linkish" onClick={onCancel}>Anuluj</button>}
      </form>
      {error && <p className="notice notice-error">{error}</p>}
    </section>
  )
}
