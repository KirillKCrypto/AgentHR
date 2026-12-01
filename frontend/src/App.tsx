import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, NavLink, Route, Routes, useNavigate } from 'react-router'

import { ApiError, fetchLlmSettings, fetchMe } from '@/api/client'
import DashboardPage from '@/pages/DashboardPage'
import FaqPage from '@/pages/FaqPage'
import InterviewPage from '@/pages/InterviewPage'
import LoginPage from '@/pages/LoginPage'
import NotFoundPage from '@/pages/NotFoundPage'
import PlanPage from '@/pages/PlanPage'
import PlansPage from '@/pages/PlansPage'
import ProfileOverviewPage from '@/pages/ProfileOverviewPage'
import ProfilePage from '@/pages/ProfilePage'
import ProfileResumesPage from '@/pages/ProfileResumesPage'
import ProfileSkillsPage from '@/pages/ProfileSkillsPage'
import ProfileTestsPage from '@/pages/ProfileTestsPage'
import ReportPage from '@/pages/ReportPage'
import SettingsPage from '@/pages/SettingsPage'
import VacanciesPage from '@/pages/VacanciesPage'
import VacancyPage from '@/pages/VacancyPage'
import VacancyUploadPage from '@/pages/VacancyUploadPage'
import { clearTokens, getAccessToken, subscribeAuth } from '@/lib/tokens'
import { useAuthToken } from '@/lib/useAuthToken'

function navLinkClass({ isActive }: { isActive: boolean }): string {
  return isActive
    ? 'font-medium text-foreground'
    : 'text-muted-foreground transition-colors hover:text-foreground'
}

function App() {
  return (
    <div className="min-h-svh bg-background text-foreground">
      <header className="border-b">
        <nav className="mx-auto flex min-h-14 max-w-5xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 text-sm">
          <Link to="/" className="font-medium">
            AgentHR
          </Link>
          <NavLink to="/" end className={navLinkClass}>
            Дашборд
          </NavLink>
          <NavLink to="/vacancies" className={navLinkClass}>
            Вакансии
          </NavLink>
          <NavLink to="/plans" className={navLinkClass}>
            Планы
          </NavLink>
          <NavLink to="/profile" className={navLinkClass}>
            Профиль
          </NavLink>
          <NavLink to="/faq" className={navLinkClass}>
            FAQ
          </NavLink>
          <NavLink to="/settings" className={navLinkClass}>
            Настройки
          </NavLink>
          <div className="ml-auto">
            <UserBadge />
          </div>
        </nav>
      </header>
      <LlmStatusBanner />
      <main className="mx-auto max-w-5xl px-4 py-10">
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/vacancies" element={<VacanciesPage />} />
          <Route path="/vacancies/new" element={<VacancyUploadPage />} />
          <Route path="/vacancies/:vacancyId" element={<VacancyPage />} />
          <Route path="/plans" element={<PlansPage />} />
          <Route path="/plans/:planId" element={<PlanPage />} />
          <Route path="/interviews/:interviewId" element={<InterviewPage />} />
          <Route path="/reports/:reportId" element={<ReportPage />} />
          <Route path="/profile" element={<ProfilePage />}>
            <Route index element={<ProfileOverviewPage />} />
            <Route path="resumes" element={<ProfileResumesPage />} />
            <Route path="skills" element={<ProfileSkillsPage />} />
            <Route path="tests" element={<ProfileTestsPage />} />
          </Route>
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="/faq" element={<FaqPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </main>
    </div>
  )
}

function LlmStatusBanner() {
  const { token } = useAuthToken()
  const settingsQuery = useQuery({
    queryKey: ['llm-settings', token],
    queryFn: () => fetchLlmSettings(token as string),
    enabled: token !== null,
    retry: false,
  })

  if (
    token === null ||
    settingsQuery.isPending ||
    settingsQuery.isError ||
    settingsQuery.data?.configured !== false
  ) {
    return null
  }

  return (
    <div className="border-b bg-muted/40">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-2 text-sm">
        <span>LLM не настроен: генерация вопросов и анализ документов недоступны.</span>
        <Link to="/settings" className="font-medium underline underline-offset-4">
          Настроить
        </Link>
      </div>
    </div>
  )
}

function UserBadge() {
  const [token, setToken] = useState<string | null>(() => getAccessToken())

  useEffect(() => subscribeAuth(() => setToken(getAccessToken())), [])

  if (token === null) {
    return (
      <Link to="/login" className="text-muted-foreground transition-colors hover:text-foreground">
        Вход
      </Link>
    )
  }

  return <UserLink token={token} />
}

function UserLink({ token }: { token: string }) {
  const navigate = useNavigate()
  const { data, isPending, error } = useQuery({
    queryKey: ['me', token],
    queryFn: () => fetchMe(token),
    retry: false,
  })

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      clearTokens()
      navigate('/login', { replace: true })
    }
  }, [error, navigate])

  if (isPending) {
    return <span className="text-muted-foreground">Загрузка…</span>
  }
  if (!data) {
    return (
      <Link to="/login" className="text-muted-foreground transition-colors hover:text-foreground">
        Вход
      </Link>
    )
  }

  return (
    <div className="flex items-center gap-3">
      <Link
        to="/profile"
        title={data.email}
        className="max-w-64 truncate font-medium transition-colors hover:text-foreground"
      >
        {data.email}
      </Link>
      <button
        type="button"
        onClick={() => {
          clearTokens()
          navigate('/login', { replace: true })
        }}
        className="text-muted-foreground transition-colors hover:text-foreground"
      >
        Выйти
      </button>
    </div>
  )
}

export default App
