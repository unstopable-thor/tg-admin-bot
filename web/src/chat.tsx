import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import type { Chat } from './types'

interface ChatContextValue {
  chats: Chat[]
  chat: Chat | null
  chatId: number | null
  loading: boolean
  selectChat: (id: number) => void
  refresh: () => void
}

const ChatContext = createContext<ChatContextValue | null>(null)

export function ChatProvider({ children }: { children: ReactNode }) {
  const query = useQuery({ queryKey: ['chats'], queryFn: () => api.get<Chat[]>('/chats') })
  const [chatId, setChatId] = useState<number | null>(() => {
    const saved = localStorage.getItem('tgab-chat')
    return saved ? Number(saved) : null
  })

  const chats = query.data ?? []

  useEffect(() => {
    if (!chats.length) return
    if (!chatId || !chats.some((chat) => chat.id === chatId)) {
      const next = chats[0].id
      setChatId(next)
      localStorage.setItem('tgab-chat', String(next))
    }
  }, [chats, chatId])

  const selectChat = useCallback((id: number) => {
    setChatId(id)
    localStorage.setItem('tgab-chat', String(id))
  }, [])

  const chat = useMemo(() => chats.find((item) => item.id === chatId) ?? null, [chats, chatId])
  const value = useMemo(
    () => ({
      chats,
      chat,
      chatId,
      loading: query.isLoading,
      selectChat,
      refresh: () => void query.refetch(),
    }),
    [chats, chat, chatId, query],
  )
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>
}

export function useChat() {
  const context = useContext(ChatContext)
  if (!context) throw new Error('useChat must be used inside ChatProvider')
  return context
}
