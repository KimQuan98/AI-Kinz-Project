import { createContext, useContext } from 'react'
import type { Me } from '../types/api'

export interface AppState {
  me: Me | null
  connected: boolean
}

export const Ctx = createContext<AppState>({ me: null, connected: false })

export const useApp = () => useContext(Ctx)
