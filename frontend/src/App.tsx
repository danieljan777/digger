import { useEffect, useState } from 'react'
import { authStatus, listArtists, logout, onDisconnected, ping, type AuthStatus } from './api'
import Batch from './screens/Batch'
import Onboarding from './screens/Onboarding'
import Setup from './screens/Setup'
import Streams from './screens/Streams'

type View = 'listen' | 'streams'

const PING_MS = 20_000
const LOGIN_NOTICES: Record<string, string> = {
  denied: 'Logowanie przerwane. Żeby korzystać z Diggera, zaakceptuj dostęp w Spotify.',
  failed: 'Logowanie się nie udało. Spróbuj jeszcze raz; jeśli to się powtarza, sprawdź Client ID i Redirect URI.',
}

/** Komunikat po powrocie z logowania (?login=…). Czytany raz, potem znika z adresu. */
function takeLoginNotice(): string | null {
  const reason = new URLSearchParams(window.location.search).get('login')
  if (reason) window.history.replaceState(null, '', window.location.pathname)
  return reason ? LOGIN_NOTICES[reason] ?? null : null
}

const loginNotice = takeLoginNotice()

function Connect({ notice, onChangeClientId }: { notice: string | null; onChangeClientId?: () => void }) {
  return (
    <section className="connect">
      <h1>Digger</h1>
      <p>Wykopuje świeże numery z okolic tego, czego słuchasz, i daje je posłuchać od razu od środka.</p>
      {notice && <p className="notice notice-error">{notice}</p>}
      <p><a className="btn" href="/api/auth/login">Połącz ze Spotify</a></p>
      <p className="dim small">Potrzebne konto Premium. Digger działa tylko na tym komputerze.</p>
      {onChangeClientId && <p><button className="linkish small" onClick={onChangeClientId}>Zmień Client ID</button></p>}
    </section>
  )
}

function LogoutButton() {
  async function run() {
    if (!window.confirm('Wylogować? Digger usunie z tego komputera zaimportowany gust, porcje i oceny. '
      + 'Playlisty w Spotify zostaną.')) return
    try {
      await logout()
      window.location.assign('/') // świeży start: odtwarzacz i stan poprzedniego konta znikają
    } catch (e) {
      window.alert((e as Error).message)
    }
  }
  return <button className="linkish small" onClick={run}>Wyloguj</button>
}

export default function App() {
  const [status, setStatus] = useState<AuthStatus | null>(null)
  const [editClientId, setEditClientId] = useState(false)
  const [imported, setImported] = useState<boolean | null>(null)
  const [view, setView] = useState<View>('listen')
  const connected = status?.connected ?? null

  const refresh = () => authStatus().then(setStatus)
    .catch(() => setStatus({ connected: false, configured: true, client_id_locked: true, redirect_uri: '' }))

  useEffect(() => {
    const off = onDisconnected(() => setStatus((s) => (s ? { ...s, connected: false } : s)))
    refresh()
    // program na Windows kończy się, gdy strona przestaje się odzywać
    const beat = window.setInterval(() => { ping().catch(() => undefined) }, PING_MS)
    return () => { off(); window.clearInterval(beat) }
  }, [])

  useEffect(() => {
    if (!connected) return
    Promise.all([listArtists('electronic'), listArtists('polish'), listArtists('unassigned')])
      .then((lists) => setImported(lists.some((l) => l.length > 0)))
      .catch(() => setImported(false))
  }, [connected])

  if (connected === null || (connected && imported === null)) {
    return <main className="shell"><p className="dim">Ładuję…</p></main>
  }
  if (status && !status.connected) {
    return (
      <main className="shell">
        {!status.configured || editClientId ? (
          <Setup redirectUri={status.redirect_uri}
            onDone={() => { setEditClientId(false); refresh() }}
            onCancel={status.configured ? () => setEditClientId(false) : undefined} />
        ) : (
          <Connect notice={loginNotice}
            onChangeClientId={status.client_id_locked ? undefined : () => setEditClientId(true)} />
        )}
      </main>
    )
  }

  if (!imported) {
    return (
      <main className="shell">
        <Onboarding onDone={() => { setImported(true); setView('streams') }} />
        <p className="account"><LogoutButton /></p>
      </main>
    )
  }

  return (
    <main className="shell">
      <header className="topbar">
        <p className="wordmark">Digger</p>
        <nav className="tabs" aria-label="Widoki">
          <button className="tab" aria-current={view === 'listen' ? 'page' : undefined} onClick={() => setView('listen')}>
            Odsłuch
          </button>
          <button className="tab" aria-current={view === 'streams' ? 'page' : undefined} onClick={() => setView('streams')}>
            Nurty
          </button>
        </nav>
        <div className="account" style={{ marginLeft: 'auto' }}>
          <button className="linkish small" onClick={() => setImported(false)}>Importuj gust ponownie</button>
          <LogoutButton />
        </div>
      </header>
      <div hidden={view !== 'listen'}><Batch active={view === 'listen'} /></div>
      {view === 'streams' && <Streams />}
    </main>
  )
}
