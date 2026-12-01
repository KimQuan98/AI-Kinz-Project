import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { api } from '../services/api'
import { onConnectionChange } from '../services/socket'
import type { Me } from '../types/api'

interface AppState {
  me: Me | null
  connected: boolean
}

const Ctx = createContext<AppState>({ me: null, connected: false })

export function AppProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    api.me().then(setMe).catch(() => setMe(null))
    return onConnectionChange(setConnected)
  }, [])

  return <Ctx.Provider value={{ me, connected }}>{children}</Ctx.Provider>
}

export const useApp = () => useContext(Ctx)
