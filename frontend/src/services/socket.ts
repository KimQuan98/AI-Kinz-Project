// Socket.IO client. The server authenticates the connection from the session
// cookie and only sends this user's events (room user:<id>).
import { io, type Socket } from 'socket.io-client'
import type { Job } from '../types/api'
import type { SequenceEvent } from '../types/video'

type Listener = (job: Job) => void
type StatusListener = (connected: boolean) => void

let socket: Socket | null = null
const jobListeners = new Set<Listener>()
const statusListeners = new Set<StatusListener>()
const sequenceListeners = new Set<(e: SequenceEvent) => void>()

function ensure(): Socket {
  if (socket) return socket
  socket = io({ path: '/socket.io', withCredentials: true, transports: ['websocket', 'polling'] })
  socket.on('connect', () => statusListeners.forEach((l) => l(true)))
  socket.on('disconnect', () => statusListeners.forEach((l) => l(false)))
  socket.on('connect_error', () => statusListeners.forEach((l) => l(false)))
  socket.on('studio:job', (job: Job) => jobListeners.forEach((l) => l(job)))
  socket.on('studio:sequence', (e: SequenceEvent) => sequenceListeners.forEach((l) => l(e)))
  return socket
}

export function onJobUpdate(l: Listener): () => void {
  ensure()
  jobListeners.add(l)
  return () => jobListeners.delete(l)
}

export function onConnectionChange(l: StatusListener): () => void {
  const s = ensure()
  statusListeners.add(l)
  l(s.connected)
  return () => statusListeners.delete(l)
}

/** A sequence was saved (by any tab of this user). */
export function onSequenceSaved(l: (e: SequenceEvent) => void): () => void {
  ensure()
  sequenceListeners.add(l)
  return () => sequenceListeners.delete(l)
}
