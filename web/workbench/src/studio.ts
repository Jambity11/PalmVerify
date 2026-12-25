import { api, syncSession } from '../../session.js'

export type Side = 'left' | 'right'
export type Person = { id: string; name: string; has_avatar: boolean; sides: Side[]; outdated_sides?: Side[] }
export type Candidate = { id: string; name: string; side: Side; score: number }
export type Debug = { original: string; roi: string; crop_ms: number; embedding_ms: number }
export type Result = {
  capture_id: string
  timestamp: string
  status: 'matched' | 'unknown' | 'empty' | 'retry' | 'enrolled' | 'sample'
  id?: string
  name?: string
  side?: Side
  has_avatar?: boolean
  score?: number
  threshold?: number
  server_ms?: number
  message?: string
  debug?: Debug
  top_k?: Candidate[]
}
export type Snapshot = {
  sequence: number
  task: { id: string; mode: 'identify' } | { id: string; mode: 'enroll'; name: string; side: Side }
  phone_connected: boolean
  phone_url: string | null
  local_scanner_url: string
  public_url: string | null
  tunnel: { status: string; message: string }
  busy: boolean
  notice: string
  model: string
  threshold: number
  samples: { id: string; debug: Pick<Debug, 'roi'> }[]
  latest: Result | null
  people: Person[]
  history: Pick<Result, 'capture_id' | 'timestamp' | 'status' | 'name' | 'side' | 'score'>[]
}

export function request<T>(path: string, token?: string, options?: RequestInit | { method: string; body: object }): Promise<T> {
  return api(path, token, options)
}

export function subscribe(token: string, onState: (state: Snapshot) => void, onConnection: (connected: boolean, message: string, terminal?: boolean) => void) {
  return syncSession(token, 'controller', onState, onConnection)
}

export const handName = (side?: Side) => side === 'left' ? '左手' : side === 'right' ? '右手' : '—'
export const scoreText = (score?: number) => score !== undefined && Number.isFinite(score) ? score.toFixed(3) : '—'
export const timeText = (timestamp: string) => new Date(timestamp).toLocaleTimeString('zh-CN', { hour12: false })
