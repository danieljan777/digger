// Skróty klawiszowe odsłuchu: ↑/W bierz, →/D dalej, spacja pauza, ← cofnij 20 s, S naprzód 20 s.
export type KeyAction = 'take' | 'skip' | 'toggle' | 'back20' | 'fwd20'

const MAP: Record<string, KeyAction> = {
  arrowup: 'take', w: 'take',
  arrowright: 'skip', d: 'skip',
  ' ': 'toggle',
  arrowleft: 'back20',
  s: 'fwd20',
}

export function keyToAction(key: string): KeyAction | null {
  return MAP[key.toLowerCase()] ?? null
}
