// Socket.IO client. The server authenticates the connection from the session
// cookie and only sends this user's events (room user:<id>).
import { io, type Socket } from 'socket.io-client'
import type { Job } from '../types/api'

type Listener = (job: Job) => void
type StatusListener = (connected: boolean) => void

let socket: Socket | null = null
const jobListeners = new Set<Listener>()
const statusListeners = new Set<StatusListener>()

function ensure(): Socket {
  if (socket) return socket
  socket = io({ path: '/socket.io', withCredentials: true, transports: ['websocket', 'polling'] })
  socket.on('connect', () => statusListeners.forEach((l) => l(true)))
  socket.on('disconnect', () => statusListeners.forEach((l) => l(false)))
  socket.on('connect_error', () => statusListeners.forEach((l) => l(false)))
  socket.on('studio:job', (job: Job) => jobListeners.forEach((l) => l(job)))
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
