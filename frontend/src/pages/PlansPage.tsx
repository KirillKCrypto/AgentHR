import { useQueries, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import {
  ApiError,
  fetchPlanProgress,
  listPlans,
  listVacancies,
  type PlanSummary,
  type VacancySummary,
} from '@/api/client'
import { CreatePlanButton } from '@/components/CreatePlanButton'
import { Badge } from '@/components/ui/badge'
import { buttonVariants } from '@/components/ui/button'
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
import { useAuthToken } from '@/lib/useAuthToken'

type Tab = 'vacancy' | 'general'

export default function PlansPage() {
  const { token, expire } = useAuthToken()
  const [tab, setTab] = useState<Tab>('vacancy')

  const plansQuery = useQuery<PlanSummary[]>({
    queryKey: ['plans', token],
    queryFn: () => listPlans(token as string),
    enabled: token !== null,
    retry: false,
  })
  const vacanciesQuery = useQuery<VacancySummary[]>({
    queryKey: ['vacancies', token],
    queryFn: () => listVacancies(token as string),
    enabled: token !== null,
    retry: false,
  })

  useEffect(() => {
    const error = plansQuery.error ?? vacanciesQuery.error
    if (error instanceof ApiError && error.status === 401) {
      expire()
    }
  }, [plansQuery.error, vacanciesQuery.error, expire])

  const plans = plansQuery.data ?? []
  const activePlans = plans.filter((plan) => plan.status === 'active')
  const activeGeneral = activePlans.find((plan) => plan.kind === 'general')
  const plannedVacancyIds = new Set(
    activePlans.filter((plan) => plan.vacancy_id).map((plan) => plan.vacancy_id),
  )
  const vacancies = vacanciesQuery.data ?? []
  const unplannedVacancies = vacancies.filter(
    (vacancy) => !plannedVacancyIds.has(vacancy.id),
  )

  const progressQueries = useQueries({
    queries: activePlans.map((plan) => ({
      queryKey: ['plan-progress', plan.id, token],
      queryFn: () => fetchPlanProgress(plan.id, token as string),
      enabled: token !== null,
      retry: false,
    })),
  })
  const progressById = new Map(
    activePlans.map((plan, index) => [plan.id, progressQueries[index]?.data]),
  )

  if (token === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Планы подготовки</CardTitle>
          <CardDescription>Войдите, чтобы открыть планы.</CardDescription>
        </CardHeader>
        <CardContent>
          <Link to="/login" className={buttonVariants()}>
            Войти
          </Link>
        </CardContent>
      </Card>
    )
  }

  if (plansQuery.isPending) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Планы подготовки</CardTitle>
          <CardDescription>Загружаем планы…</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  if (plansQuery.isError) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Планы подготовки</CardTitle>
          <CardDescription>{errorMessage(plansQuery.error)}</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  const visible = plans.filter((plan) => plan.kind === tab)

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Планы подготовки</CardTitle>
          <CardDescription>
            Планы по конкретным вакансиям и общий план по профилю.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setTab('vacancy')}
            className={buttonVariants({
              variant: tab === 'vacancy' ? 'default' : 'outline',
              size: 'sm',
            })}
          >
            По вакансиям
          </button>
          <button
            type="button"
            onClick={() => setTab('general')}
            className={buttonVariants({
              variant: tab === 'general' ? 'default' : 'outline',
              size: 'sm',
            })}
          >
            Общий
          </button>
          {tab === 'general' ? (
            activeGeneral ? (
              <Link
                to={`/plans/${activeGeneral.id}`}
                className={buttonVariants({ variant: 'outline' })}
              >
                Открыть общий план
              </Link>
            ) : (
              <CreatePlanButton label="Построить общий план" />
            )
          ) : null}
        </CardContent>
      </Card>

      {visible.length === 0 ? (
        tab === 'general' ? (
          <Card>
            <CardHeader>
              <CardTitle>Общего плана пока нет</CardTitle>
              <CardDescription>
                Постройте общий план по профилю знаний. Пока активный план есть, новый
                не создаётся.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {activeGeneral ? (
                <Link
                  to={`/plans/${activeGeneral.id}`}
                  className={buttonVariants({ variant: 'outline' })}
                >
                  Открыть общий план
                </Link>
              ) : (
                <CreatePlanButton label="Построить общий план" />
              )}
            </CardContent>
          </Card>
        ) : (
          <VacancyPlanSuggestions
            vacancies={unplannedVacancies}
            allCount={vacancies.length}
            isPending={vacanciesQuery.isPending}
            error={vacanciesQuery.error}
          />
        )
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {visible.map((plan) => {
            const progress = progressById.get(plan.id)
            return (
              <Card key={plan.id}>
                <CardHeader>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant={plan.kind === 'vacancy' ? 'default' : 'outline'}>
                      {plan.kind === 'vacancy' ? 'По вакансии' : 'Общий'}
                    </Badge>
                    {plan.status !== 'active' ? (
                      <Badge variant="secondary">{plan.status}</Badge>
                    ) : null}
                  </div>
                  <CardTitle>{plan.title}</CardTitle>
                  <CardDescription>
                    {plan.vacancy_title ? `${plan.vacancy_title} · ` : ''}
                    {plan.topic_count} тем
                    {plan.created_at ? ` · ${formatDate(plan.created_at)}` : ''}
                  </CardDescription>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  {plan.status === 'active' && progress ? (
                    <>
                      <div className="flex items-end justify-between gap-2">
                        <span className="text-2xl font-medium">
                          {Math.round(progress.progress * 100)}%
                        </span>
                        <span className="text-xs text-muted-foreground">
                          тестов {progress.tests_completed} · закрыто{' '}
                          {progress.completed_count}
                        </span>
                      </div>
                      <Progress value={Math.round(progress.progress * 100)} />
                    </>
                  ) : null}
                  <Link
                    to={`/plans/${plan.id}`}
                    className={buttonVariants({ variant: 'outline' })}
                  >
                    Открыть план
                  </Link>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}
    </div>
  )
}

function VacancyPlanSuggestions({
  vacancies,
  allCount,
  isPending,
  error,
}: {
  vacancies: VacancySummary[]
  allCount: number
  isPending: boolean
  error: unknown
}) {
  if (isPending) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Планы по вакансиям</CardTitle>
          <CardDescription>Загружаем вакансии…</CardDescription>
        </CardHeader>
      </Card>
    )
  }
  if (error) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Планы по вакансиям</CardTitle>
          <CardDescription>{errorMessage(error)}</CardDescription>
        </CardHeader>
      </Card>
    )
  }
  if (vacancies.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>{allCount === 0 ? 'Вакансий пока нет' : 'Все планы созданы'}</CardTitle>
          <CardDescription>
            {allCount === 0
              ? 'Загрузите вакансию на странице «Вакансии», затем вернитесь сюда и постройте план.'
              : 'Для всех загруженных вакансий уже есть активные планы.'}
          </CardDescription>
        </CardHeader>
        {allCount === 0 ? (
          <CardContent>
            <Link to="/vacancies" className={buttonVariants({ variant: 'outline' })}>
              Открыть вакансии
            </Link>
          </CardContent>
        ) : null}
      </Card>
    )
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Построить план по вакансии</CardTitle>
        <CardDescription>
          Для этих вакансий плана ещё нет. Создайте план, чтобы получить темы подготовки.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {vacancies.map((vacancy) => (
          <div
            key={vacancy.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-md border p-3"
          >
            <div className="flex flex-col gap-1">
              <span className="font-medium">{vacancy.title ?? 'Без названия'}</span>
              <span className="text-xs text-muted-foreground">
                {vacancy.company ?? 'Компания не указана'}
                {vacancy.created_at ? ` · ${formatDate(vacancy.created_at)}` : ''}
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              <Link
                to={`/vacancies/${vacancy.id}`}
                className={buttonVariants({ variant: 'ghost', size: 'sm' })}
              >
                Открыть вакансию
              </Link>
              <CreatePlanButton
                vacancyId={vacancy.id}
                label="Построить план по вакансии"
              />
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
  )
}
