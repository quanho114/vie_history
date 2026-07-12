import { useEffect, lazy, Suspense } from "react"
import { Navigate, Route, Routes } from "react-router-dom"
import { AppShell } from "@/components/layout"
import { useAuthStore } from "@/stores/authStore"
import { ErrorBoundary } from "@/components/ErrorBoundary"
import { PageSkeleton } from "@/components/ui"
import { ToastContainer } from "@/components/ui/ToastContainer"
import { ConfirmModal } from "@/components/ui/ConfirmModal"

// Lazy load all pages — reduces initial bundle size by loading
// each page only when its route is first accessed.
const ChatPage = lazy(() => import("@/pages/ChatPage").then(m => ({ default: m.ChatPage })))
const DocumentsPage = lazy(() => import("@/pages/DocumentsPage").then(m => ({ default: m.DocumentsPage })))
const DocumentDetailPage = lazy(() => import("@/pages/DocumentDetailPage").then(m => ({ default: m.DocumentDetailPage })))
const LoginPage = lazy(() => import("@/pages/LoginPage").then(m => ({ default: m.LoginPage })))
const BenchmarkPage = lazy(() => import("@/pages/BenchmarkPage").then(m => ({ default: m.BenchmarkPage })))
const NotFoundPage = lazy(() => import("@/pages/NotFoundPage").then(m => ({ default: m.NotFoundPage })))

export default function App() {
  const { isAuthenticated, checkAuth, logout } = useAuthStore()

  useEffect(() => {
    checkAuth()
  }, [checkAuth])

  // Auto-logout when any API call returns 401 (token expired)
  useEffect(() => {
    const handleExpired = () => {
      logout()
    }
    window.addEventListener("auth:expired", handleExpired)
    return () => window.removeEventListener("auth:expired", handleExpired)
  }, [logout])

  const defaultRedirect = "/chat"
  const protectedRoutes = isAuthenticated ? <AppShell /> : <Navigate to="/login" replace />
  return (
    <ErrorBoundary
      onError={(error, errorInfo) => {
        // Log to error reporting service
        console.error('App Error:', error, errorInfo)
      }}
    >
      <Routes>
        <Route path="/login" element={isAuthenticated ? <Navigate to={defaultRedirect} replace /> : <Suspense fallback={<PageSkeleton />}><LoginPage /></Suspense>} />
        <Route element={protectedRoutes}>
          <Route index element={<Navigate to={defaultRedirect} replace />} />
          <Route path="/chat" element={<Suspense fallback={<PageSkeleton />}><ChatPage /></Suspense>} />
          <Route path="/documents" element={<Suspense fallback={<PageSkeleton />}><DocumentsPage /></Suspense>} />
          <Route path="/documents/:id" element={<Suspense fallback={<PageSkeleton />}><DocumentDetailPage /></Suspense>} />
          <Route path="/benchmark" element={<Suspense fallback={<PageSkeleton />}><BenchmarkPage /></Suspense>} />
          <Route path="/ingest" element={<Navigate to="/documents" replace />} />

        </Route>
        {/* 404 – outside AppShell so no sidebar */}
        <Route path="*" element={<Suspense fallback={<PageSkeleton />}><NotFoundPage /></Suspense>} />
      </Routes>
      <ToastContainer />
      <ConfirmModal />
    </ErrorBoundary>
  )
}
