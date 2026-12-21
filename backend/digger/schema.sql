CREATE TABLE IF NOT EXISTS auth (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  access_token TEXT,
  refresh_token TEXT,
  expires_at INTEGER
);

CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS artist (
  id INTEGER PRIMARY KEY,
  spotify_id TEXT UNIQUE,
  deezer_id INTEGER,
  mbid TEXT,
  name TEXT NOT NULL,
  genres TEXT,
  stream TEXT CHECK (stream IN ('electronic', 'polish', 'excluded')),
  stream_locked INTEGER DEFAULT 0,
  is_rap INTEGER DEFAULT 0,
  rap_unlocked INTEGER DEFAULT 0,
  profile_weight REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS track (
  id INTEGER PRIMARY KEY,
  spotify_id TEXT UNIQUE,
  uri TEXT,
  isrc TEXT,
  deezer_id INTEGER,
  title TEXT,
  artists_json TEXT,
  album TEXT,
  label TEXT,
  release_date TEXT,
  duration_ms INTEGER,
  cover_url TEXT,
  profile_weight REAL DEFAULT 0,
  bpm REAL,
  bpm_status TEXT CHECK (bpm_status IN ('ok', 'missing', 'error')),
  energy REAL
);

CREATE TABLE IF NOT EXISTS known_track (
  norm_key TEXT NOT NULL,
  spotify_id TEXT,
  PRIMARY KEY (norm_key, spotify_id)
);

CREATE TABLE IF NOT EXISTS source (
  id INTEGER PRIMARY KEY,
  type TEXT CHECK (type IN ('similar', 'label', 'remixer', 'two_hop', 'fav_new')),
  value TEXT,
  stream TEXT,
  hits INTEGER DEFAULT 0,
  tries INTEGER DEFAULT 0,
  UNIQUE (type, value, stream)
);

CREATE TABLE IF NOT EXISTS batch (
  id INTEGER PRIMARY KEY,
  stream TEXT,
  status TEXT CHECK (status IN ('building', 'ready', 'failed')),
  bpm_min REAL,
  bpm_max REAL,
  notes TEXT,
  created_at TEXT
);

CREATE TABLE IF NOT EXISTS batch_item (
  batch_id INTEGER REFERENCES batch(id),
  position INTEGER,
  track_id INTEGER REFERENCES track(id),
  source_id INTEGER REFERENCES source(id),
  reason TEXT,
  PRIMARY KEY (batch_id, position)
);

CREATE TABLE IF NOT EXISTS decision (
  id INTEGER PRIMARY KEY,
  batch_id INTEGER,
  position INTEGER,
  track_id INTEGER,
  action TEXT CHECK (action IN ('take', 'skip')),
  created_at TEXT,
  UNIQUE (batch_id, position)
);

CREATE TABLE IF NOT EXISTS playlist (
  stream TEXT PRIMARY KEY,
  spotify_id TEXT
);

CREATE TABLE IF NOT EXISTS cache_http (
  key TEXT PRIMARY KEY,
  body TEXT,
  expires_at INTEGER
);
