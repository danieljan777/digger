import { useEffect, useState } from 'react'
import { authStatus, listArtists, onDisconnected } from './api'
import Batch from './screens/Batch'
import Onboarding from './screens/Onboarding'
import Streams from './screens/Streams'

type View = 'listen' | 'streams'

function Connect() {
  return (
    <section className="connect">
      <h1>Digger</h1>
      <p>Wykopuje świeże numery z okolic tego, czego słuchasz, i daje je posłuchać od razu od środka.</p>
      <p><a className="btn" href="/api/auth/login">Połącz ze Spotify</a></p>
      <p className="dim small">Potrzebne konto Premium. Digger działa tylko na tym komputerze.</p>
    </section>
  )
}

export default function App() {
  const [connected, setConnected] = useState<boolean | null>(null)
  const [imported, setImported] = useState<boolean | null>(null)
  const [view, setView] = useState<View>('listen')

  useEffect(() => {
    const off = onDisconnected(() => setConnected(false))
    authStatus().then((s) => setConnected(s.connected)).catch(() => setConnected(false))
    return off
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
  if (!connected) return <main className="shell"><Connect /></main>

  if (!imported) {
    return (
      <main className="shell">
        <Onboarding onDone={() => { setImported(true); setView('streams') }} />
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
        <button className="linkish small" style={{ marginLeft: 'auto' }} onClick={() => setImported(false)}>
          Importuj gust ponownie
        </button>
      </header>
      <div hidden={view !== 'listen'}><Batch active={view === 'listen'} /></div>
      {view === 'streams' && <Streams />}
    </main>
  )
}
