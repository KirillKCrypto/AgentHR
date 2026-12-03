import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'

import {
  ApiError,
  fetchGaps,
  fetchProfile,
  fetchVacancy,
  listResumes,
  type GapAnalysisRead,
  type ResumeSummary,
  type VacancyRead,
} from '@/api/client'
import { Button, buttonVariants } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { CollapsibleCard } from '@/components/CollapsibleCard'
import { VacancyAssessment } from '@/components/VacancyAssessment'
import { StartInterviewButton } from '@/components/StartInterviewButton'
import { errorMessage } from '@/lib/errors'
import { formatDate } from '@/lib/labels'
import { useAuthToken } from '@/lib/useAuthToken'

export default function VacancyPage() {
  const { vacancyId } = useParams<{ vacancyId: string }>()
  const { token, expire } = useAuthToken()
  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null)

  const vacancyQuery = useQuery<VacancyRead>({
    queryKey: ['vacancy', vacancyId, token],
    queryFn: () => fetchVacancy(vacancyId as string, token as string),
    enabled: token !== null && Boolean(vacancyId),
    retry: false,
  })

  const resumesQuery = useQuery<ResumeSummary[]>({
    queryKey: ['resumes', token],
    queryFn: () => listResumes(token as string),
    enabled: token !== null,
    retry: false,
  })

  useEffect(() => {
    const resumes = resumesQuery.data
    if (!resumes) {
      return
    }
    if (resumes.length === 0) {
      setSelectedResumeId(null)
      return
    }
    if (selectedResumeId && resumes.some((resume) => resume.id === selectedResumeId)) {
      return
    }
    setSelectedResumeId(resumes.find((resume) => resume.is_active)?.id ?? resumes[0].id)
  }, [resumesQuery.data, selectedResumeId])

  const gapsQuery = useQuery<GapAnalysisRead>({
    queryKey: ['gaps', vacancyId, selectedResumeId, token],
    queryFn: () => fetchGaps(vacancyId as string, token as string, selectedResumeId),
    enabled: token !== null && Boolean(vacancyId),
    retry: false,
  })

  const profileQuery = useQuery({
    queryKey: ['profile', token],
    queryFn: () => fetchProfile(token as string),
    enabled: token !== null,
    retry: false,
  })

  const error =
    vacancyQuery.error ??
    gapsQuery.error ??
    profileQuery.error ??
    resumesQuery.error
  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      expire()
    }
  }, [error, expire])

  if (token === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Вакансия</CardTitle>
          <CardDescription>Войдите, чтобы открыть вакансию.</CardDescription>
        </CardHeader>
        <CardContent>
          <Link to="/login" className={buttonVariants()}>
            Войти
          </Link>
        </CardContent>
      </Card>
    )
  }

  if (vacancyQuery.isPending) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Вакансия</CardTitle>
          <CardDescription>Загружаем вакансию…</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  if (vacancyQuery.isError || !vacancyQuery.data) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Вакансия</CardTitle>
          <CardDescription>{errorMessage(vacancyQuery.error)}</CardDescription>
        </CardHeader>
        <CardContent>
          <Link to="/profile/skills" className={buttonVariants({ variant: 'outline' })}>
            К профилю
          </Link>
        </CardContent>
      </Card>
    )
  }

  const vacancy = vacancyQuery.data
  const gaps = gapsQuery.data
  const hasProfile = (profileQuery.data?.topics.length ?? 0) > 0

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>{vacancy.title ?? 'Вакансия без названия'}</CardTitle>
          <CardDescription>
            {vacancy.company ? `${vacancy.company} · ` : ''}
            {formatDate(vacancy.created_at)}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <StartInterviewButton vacancyId={vacancy.id} />
          <Link
            to={`/profile/skills?vacancy=${vacancy.id}`}
            className={buttonVariants({ variant: 'outline' })}
          >
            Профиль знаний
          </Link>
          <Link to="/vacancies/new" className={buttonVariants({ variant: 'ghost' })}>
            Проверить другую вакансию
          </Link>
        </CardContent>
      </Card>

      <CollapsibleCard
        title="Текст вакансии"
        description="Исходные требования, по которым построена оценка."
        storageKey="vacancy-text"
      >
        <div className="max-h-96 overflow-auto rounded-md border bg-muted/40 p-4">
          <pre className="whitespace-pre-wrap font-sans text-sm">{vacancy.raw_text}</pre>
        </div>
      </CollapsibleCard>

      {resumesQuery.data && resumesQuery.data.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Резюме для оценки</CardTitle>
            <CardDescription>
              Готовность и разрывы считаются по выбранному резюме. Активное резюме
              используется по умолчанию.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {resumesQuery.data.map((resume) => (
              <Button
                key={resume.id}
                type="button"
                size="sm"
                variant={resume.id === selectedResumeId ? 'default' : 'outline'}
                onClick={() => setSelectedResumeId(resume.id)}
              >
                {resume.title ?? 'Резюме без названия'}
                {resume.is_active ? ' · активно' : ''}
              </Button>
            ))}
          </CardContent>
        </Card>
      ) : null}

      {gaps ? (
        <VacancyAssessment
          vacancy={vacancy}
          gaps={gaps}
          hasProfile={hasProfile}
          token={token}
          onUnauthorized={expire}
        />
      ) : gapsQuery.isError ? (
        <Card>
          <CardHeader>
            <CardTitle>Оценка недоступна</CardTitle>
            <CardDescription>{errorMessage(gapsQuery.error)}</CardDescription>
          </CardHeader>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Оценка</CardTitle>
            <CardDescription>Считаем готовность…</CardDescription>
          </CardHeader>
        </Card>
      )}
    </div>
  )
}
