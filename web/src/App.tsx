import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, RequireAuth } from './auth'
import { ChatProvider } from './chat'
import { I18nProvider } from './i18n'
import { Layout } from './layout'
import { ToastProvider } from './ui'
import { LoginPage } from './pages/LoginPage'
import { DashboardPage } from './pages/DashboardPage'
import { ChatsPage } from './pages/ChatsPage'
import { ChatDetailPage } from './pages/ChatDetailPage'
import { MembersPage } from './pages/MembersPage'
import { TaggingPage } from './pages/TaggingPage'
import { PostsPage } from './pages/PostsPage'
import { DigestsPage } from './pages/DigestsPage'
import { AIPage } from './pages/AIPage'
import { GamificationPage } from './pages/GamificationPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { InvitesPage } from './pages/InvitesPage'
import { LogsPage } from './pages/LogsPage'
import { SystemPage } from './pages/SystemPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15_000,
      refetchOnWindowFocus: false,
    },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <I18nProvider>
        <ToastProvider>
          <AuthProvider>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route
                element={
                  <RequireAuth>
                    <ChatProvider>
                      <Layout />
                    </ChatProvider>
                  </RequireAuth>
                }
              >
                <Route index element={<DashboardPage />} />
                <Route path="/chats" element={<ChatsPage />} />
                <Route path="/chats/:chatId" element={<ChatDetailPage />} />
                <Route path="/members" element={<MembersPage />} />
                <Route path="/tagging" element={<TaggingPage />} />
                <Route path="/posts" element={<PostsPage />} />
                <Route path="/digests" element={<DigestsPage />} />
                <Route path="/ai" element={<AIPage />} />
                <Route path="/gamification" element={<GamificationPage />} />
                <Route path="/analytics" element={<AnalyticsPage />} />
                <Route path="/invites" element={<InvitesPage />} />
                <Route path="/logs" element={<LogsPage />} />
                <Route path="/system" element={<SystemPage />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Route>
            </Routes>
          </AuthProvider>
        </ToastProvider>
      </I18nProvider>
    </QueryClientProvider>
  )
}
