import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import {
  ApiError,
  fetchDashboard,
  fetchLlmSettings,
  fetchMe,
  type DashboardRead,
} from '@/api/client'
import { Badge } from '@/components/ui/badge'
import { Button, buttonVariants } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { errorMessage } from '@/lib/errors'
import { formatDate } from '@/lib/labels'
import { clearTokens, getAccessToken } from '@/lib/tokens'

export default function DashboardPage() {
  const navigate = useNavigate()
  const [token, setToken] = useState<string | null>(() => getAccessToken())

  const meQuery = useQuery({
    queryKey: ['me', token],
    queryFn: () => fetchMe(token as string),
    enabled: token !== null,
    retry: false,
  })

  const dashboardQuery = useQuery<DashboardRead>({
    queryKey: ['dashboard', token],
    queryFn: () => fetchDashboard(token as string),
    enabled: token !== null,
    retry: false,
  })

  const llmQuery = useQuery({
    queryKey: ['llm-settings', token],
    queryFn: () => fetchLlmSettings(token as string),
    enabled: token !== null,
    retry: false,
  })

  useEffect(() => {
    const error = meQuery.error ?? dashboardQuery.error
    if (error instanceof ApiError && error.status === 401) {
      clearTokens()
      setToken(null)
    }
  }, [meQuery.error, dashboardQuery.error])


  if (token === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Дашборд</CardTitle>
          <CardDescription>Войдите, чтобы увидеть прогресс подготовки.</CardDescription>
        </CardHeader>
        <CardContent>
          <Button onClick={() => navigate('/login')}>Войти</Button>
        </CardContent>
      </Card>
    )
  }

  if (meQuery.isPending || dashboardQuery.isPending) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Дашборд</CardTitle>
          <CardDescription>Собираем прогресс…</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  if (meQuery.isError || dashboardQuery.isError || !dashboardQuery.data) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Дашборд</CardTitle>
          <CardDescription>
            {errorMessage(dashboardQuery.error ?? meQuery.error)}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Button variant="outline" onClick={() => void dashboardQuery.refetch()}>
            Повторить
          </Button>
        </CardContent>
      </Card>
    )
  }

  const data = dashboardQuery.data
  const hasProfile = data.profile.topics_count > 0
  const hasVacancy = data.vacancy !== null
  const lastInterview = data.last_interview
  const steps = [
    {
      done: llmQuery.data?.configured === true,
      label: 'Добавить LLM-ключ',
      to: '/settings',
    },
    { done: hasProfile, label: 'Загрузить резюме', to: '/profile/resumes' },
    { done: hasVacancy, label: 'Добавить вакансию', to: '/vacancies/new' },
    {
      done: data.plan !== null,
      label: 'Построить план подготовки',
      to: data.vacancy ? `/vacancies/${data.vacancy.id}` : '/profile',
    },
    {
      done: data.tests.completed_count > 0,
      label: 'Пройти первый тест',
      to: '/profile/tests',
    },
    {
      done: data.activity.interviews_completed > 0,
      label: 'Пройти первое интервью',
      to: data.vacancy ? `/vacancies/${data.vacancy.id}` : '/vacancies',
    },
  ]
  const nextStep = steps.find((step) => !step.done)
  const completedSteps = steps.filter((step) => step.done).length

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Дашборд</CardTitle>
          <CardDescription>
            {hasProfile
              ? hasVacancy
                ? 'Смотрите последний результат, план подготовки и следующий шаг.'
                : 'Профиль готов. Загрузите вакансию — покажем разрывы и что подтянуть.'
              : 'AgentHR помогает подготовиться к техническому интервью по конкретной вакансии. Начните с резюме: построим профиль знаний, покажем пробелы и соберём план.'}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2">
          {!hasProfile ? (
            <Link to="/profile/resumes" className={buttonVariants()}>
              Загрузить резюме
            </Link>
          ) : !hasVacancy ? (
            <Link to="/vacancies/new" className={buttonVariants()}>
              Проверить вакансию
            </Link>
          ) : (
            <Link
              to={`/vacancies/${data.vacancy?.id}`}
              className={buttonVariants()}
            >
              {lastInterview ? 'Открыть вакансию' : 'Пройти интервью'}
            </Link>
          )}
          {lastInterview ? (
            <Link
              to={`/reports/${lastInterview.id}`}
              className={buttonVariants({ variant: 'outline' })}
            >
              Последний отчёт
            </Link>
          ) : null}
          {hasProfile ? (
            <Link to="/profile/skills" className={buttonVariants({ variant: 'outline' })}>
              Профиль знаний
            </Link>
          ) : null}
        </CardContent>
      </Card>

      {nextStep && !llmQuery.isPending ? (
        <Card>
          <CardHeader>
            <CardTitle>Быстрый старт</CardTitle>
            <CardDescription>
              Выполнено {completedSteps} из {steps.length}. Следующий шаг:{' '}
              {nextStep.label.toLowerCase()}.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {steps.map((step) => (
              <div
                key={step.label}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-2 text-sm"
              >
                <Link to={step.to} className="flex items-center gap-2">
                  <span className={step.done ? 'text-foreground' : 'text-muted-foreground'}>
                    {step.done ? '✓' : '○'}
                  </span>
                  <span className={step.done ? 'text-muted-foreground line-through' : ''}>
                    {step.label}
                  </span>
                </Link>
                {step === nextStep ? <Badge>следующий шаг</Badge> : null}
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {data.active_interview ? (
        <Card>
          <CardHeader>
            <CardTitle>Незавершённое интервью</CardTitle>
            <CardDescription>
              {data.active_interview.vacancy_title ?? 'Интервью по вакансии'} ·
              отвечено {data.active_interview.answered_count} из{' '}
              {data.active_interview.max_questions}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <Progress
              value={Math.round(
                (data.active_interview.answered_count /
                  Math.max(1, data.active_interview.max_questions)) *
                  100,
              )}
            />
            <div>
              <Link
                to={`/interviews/${data.active_interview.id}`}
                className={buttonVariants()}
              >
                Продолжить интервью
              </Link>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {data.review_topics.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Пора повторить</CardTitle>
            <CardDescription>
              Темы, у которых подошёл срок повторения.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-2">
            {data.review_topics.map((topic) => (
              <div
                key={topic.topic_key}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-2"
              >
                <span className="text-sm">{topic.topic_name}</span>
                <span className="text-xs text-muted-foreground">
                  уровень {topic.current_level} · интервал {topic.review_interval_days} дн.
                </span>
              </div>
            ))}
            <Link to="/profile/skills" className={buttonVariants({ variant: 'outline' })}>
              Открыть профиль
            </Link>
          </CardContent>
        </Card>
      ) : null}

      <div className="grid gap-4 md:grid-cols-3">
        <StatCard
          label="Тем в профиле"
          value={data.profile.topics_count}
          hint={`${data.profile.confirmed_count} подтверждено`}
        />
        <StatCard
          label="Пройдено тестов"
          value={data.tests.completed_count}
          hint={
            data.tests.average_level === null ||
            data.tests.average_level === undefined
              ? 'Средний уровень пока не считается'
              : `Средний уровень ${Math.round(data.tests.average_level)}`
          }
        />
        <StatCard
          label="Пройдено интервью"
          value={data.activity.interviews_completed}
          hint={`Тестов: ${data.activity.tests_completed}`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Последнее интервью</CardTitle>
            <CardDescription>
              {lastInterview?.vacancy_title ?? 'Интервью по вакансии'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {lastInterview ? (
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-end gap-3">
                  <span className="text-4xl font-medium">
                    {lastInterview.level ?? 0}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    итоговый уровень · {Math.round(lastInterview.score ?? 0)}/100
                  </span>
                  {typeof lastInterview.delta === 'number' ? (
                    <Badge variant={lastInterview.delta >= 0 ? 'default' : 'destructive'}>
                      {lastInterview.delta >= 0 ? '+' : ''}
                      {lastInterview.delta} к прошлому
                    </Badge>
                  ) : (
                    <Badge variant="outline">первое интервью</Badge>
                  )}
                </div>
                <span className="text-sm text-muted-foreground">
                  {lastInterview.finished_at
                    ? formatDate(lastInterview.finished_at)
                    : '—'}
                </span>
                <div className="flex flex-wrap gap-2">
                  <Link
                    to={`/reports/${lastInterview.id}`}
                    className={buttonVariants()}
                  >
                    Открыть отчёт
                  </Link>
                  {lastInterview.vacancy_id ? (
                    <Link
                      to={`/vacancies/${lastInterview.vacancy_id}`}
                      className={buttonVariants({ variant: 'outline' })}
                    >
                      К вакансии
                    </Link>
                  ) : null}
                </div>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Интервью пока не пройдено. Откройте вакансию и запустите тренировку.
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>План подготовки</CardTitle>
              {data.plan ? (
                <Badge variant={data.plan.kind === 'vacancy' ? 'default' : 'outline'}>
                  {data.plan.kind === 'vacancy' ? 'По вакансии' : 'Общий'}
                </Badge>
              ) : null}
            </div>
            <CardDescription>
              {data.plan ? data.plan.title : 'Плана пока нет'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {data.plan ? (
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-end justify-between gap-2">
                  <span className="text-3xl font-medium">
                    {Math.round(data.plan.progress * 100)}%
                  </span>
                  <span className="text-sm text-muted-foreground">
                    закрыто {data.plan.completed_count} из {data.plan.topic_count} тем ·
                    тестов {data.plan.tests_completed}, зачтено {data.plan.tests_passed}
                  </span>
                </div>
                <Progress value={Math.round(data.plan.progress * 100)} />
                {data.plan.average_score !== null &&
                data.plan.average_score !== undefined ? (
                  <span className="text-xs text-muted-foreground">
                    средний балл тестов {Math.round(data.plan.average_score * 100)}%
                  </span>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  <Link
                    to={`/plans/${data.plan.id}`}
                    className={buttonVariants({ variant: 'outline' })}
                  >
                    Открыть план
                  </Link>
                  <Link to="/plans" className={buttonVariants({ variant: 'ghost' })}>
                    Все планы
                  </Link>
                </div>
              </div>
            ) : (
              <div className="flex flex-col gap-3">
                <p className="text-sm text-muted-foreground">
                  План строится по пробелам вакансии, слабым и незатронутым темам
                  интервью.
                </p>
                <Link
                  to={data.vacancy ? `/vacancies/${data.vacancy.id}` : '/profile'}
                  className={buttonVariants({ variant: 'outline' })}
                >
                  {data.vacancy ? 'Построить план' : 'Открыть профиль'}
                </Link>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>История интервью</CardTitle>
          <CardDescription>Последние завершённые тренировки.</CardDescription>
        </CardHeader>
        <CardContent>
          {data.interview_history.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              История появится после первого интервью.
            </p>
          ) : (
            <div className="flex flex-col gap-3">
              {data.interview_history.map((item) => (
                <Link
                  key={item.id}
                  to={`/reports/${item.id}`}
                  className="flex flex-col gap-1 rounded-md p-2 transition-colors hover:bg-muted/50"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-medium">
                      {item.vacancy_title ?? 'Интервью'}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {item.finished_at ? formatDate(item.finished_at) : '—'} ·{' '}
                      {item.level ?? 0}/100
                    </span>
                  </div>
                  <Progress value={Math.round(item.score ?? 0)} />
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function StatCard({
  label,
  value,
  hint,
}: {
  label: string
  value: number
  hint: string
}) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-1 pt-4">
        <span className="text-3xl font-medium">{value}</span>
        <span className="text-sm font-medium">{label}</span>
        <span className="text-xs text-muted-foreground">{hint}</span>
      </CardContent>
    </Card>
  )
}
