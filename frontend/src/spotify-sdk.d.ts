// Minimalne typy Spotify Web Playback SDK (https://sdk.scdn.co/spotify-player.js).
declare namespace Spotify {
  interface PlaybackState {
    paused: boolean
    position: number
    duration: number
    track_window: { current_track: { uri: string } | null }
  }
  interface ErrorPayload { message: string }
  interface PlayerOptions {
    name: string
    getOAuthToken: (cb: (token: string) => void) => void
    volume?: number
  }
  class Player {
    constructor(options: PlayerOptions)
    connect(): Promise<boolean>
    disconnect(): void
    addListener(event: 'ready' | 'not_ready', cb: (d: { device_id: string }) => void): boolean
    addListener(event: 'player_state_changed', cb: (s: PlaybackState | null) => void): boolean
    addListener(
      event: 'initialization_error' | 'authentication_error' | 'account_error' | 'playback_error',
      cb: (e: ErrorPayload) => void,
    ): boolean
    getCurrentState(): Promise<PlaybackState | null>
    togglePlay(): Promise<void>
    seek(positionMs: number): Promise<void>
    activateElement(): Promise<void>
  }
}

interface Window {
  Spotify?: typeof Spotify
  onSpotifyWebPlaybackSDKReady?: () => void
}
