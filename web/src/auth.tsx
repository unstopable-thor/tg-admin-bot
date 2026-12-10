import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, setCsrfToken } from './api'
import type { Flags, User } from './types'

interface AuthState {
  user: User | null
  flags: Flags | null
  loading: boolean
}

interface AuthContextValue extends AuthState {
  csrf: string
  loginPassword: (login: string, password: string) => Promise<void>
  loginTelegram: (payload: Record<string, string>) => Promise<void>
  logout: () => Promise<void>
  refresh: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ user: null, flags: null, loading: true })
  const [csrf, setCsrf] = useState('')

  const apply = useCallback((payload: { user: User; csrf_token: string; flags: Flags }) => {
    setCsrfToken(payload.csrf_token)
    setCsrf(payload.csrf_token)
    setState({ user: payload.user, flags: payload.flags, loading: false })
  }, [])

  const load = useCallback(async () => {
    try {
      const payload = await api.get<{ user: User; csrf_token: string; flags: Flags }>('/auth/me')
      apply(payload)
    } catch {
      setState({ user: null, flags: null, loading: false })
    }
  }, [apply])

  useEffect(() => {
    void load()
    const onUnauthorized = () => {
      setCsrfToken('')
      setState({ user: null, flags: null, loading: false })
    }
    window.addEventListener('auth:unauthorized', onUnauthorized)
    return () => window.removeEventListener('auth:unauthorized', onUnauthorized)
  }, [load])

  const loginPassword = useCallback(
    async (login: string, password: string) => {
      const payload = await api.post<{ user: User; csrf_token: string; flags: Flags }>('/auth/login', {
        login: login.trim() || null,
        password,
      })
      apply(payload)
    },
    [apply],
  )

  const loginTelegram = useCallback(
    async (payload: Record<string, string>) => {
      const result = await api.post<{ user: User; csrf_token: string; flags: Flags }>('/auth/telegram', {
        payload,
      })
      apply(result)
    },
    [apply],
  )

  const logout = useCallback(async () => {
    try {
      await api.post('/auth/logout')
    } finally {
      setCsrfToken('')
      setState({ user: null, flags: null, loading: false })
    }
  }, [])

  const value = useMemo(
    () => ({ ...state, csrf, loginPassword, loginTelegram, logout, refresh: load }),
    [state, csrf, loginPassword, loginTelegram, logout, load],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <div className="skeleton h-24 w-24 rounded-2xl" />
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return <>{children}</>
}
