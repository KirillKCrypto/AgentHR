import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { Link } from 'react-router'

import {
  ApiError,
  fetchProfile,
  type ProfileRead,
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
import { CollapsibleCard } from '@/components/CollapsibleCard'
import { CreatePlanButton } from '@/components/CreatePlanButton'
import { errorMessage } from '@/lib/errors'
import { formatDate, sourceLabel } from '@/lib/labels'
import { useAuthToken } from '@/lib/useAuthToken'

type ProfileTopic = ProfileRead['topics'][number]

export default function ProfileSkillsPage() {
  const { token, expire } = useAuthToken()

  const profileQuery = useQuery({
    queryKey: ['profile', token],
    queryFn: () => fetchProfile(token as string),
    enabled: token !== null,
    retry: false,
  })

  useEffect(() => {
    const error = profileQuery.error
    if (error instanceof ApiError && error.status === 401) {
      expire()
    }
  }, [profileQuery.error, expire])

  if (token === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Профиль знаний</CardTitle>
          <CardDescription>Войдите, чтобы увидеть свой профиль.</CardDescription>
        </CardHeader>
        <CardContent>
          <Link to="/login" className={buttonVariants()}>
            Войти
          </Link>
        </CardContent>
      </Card>
    )
  }

  if (profileQuery.isPending) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Профиль знаний</CardTitle>
          <CardDescription>Загружаем профиль…</CardDescription>
        </CardHeader>
      </Card>
    )
  }

  if (profileQuery.isError || !profileQuery.data) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Профиль знаний</CardTitle>
          <CardDescription>{errorMessage(profileQuery.error)}</CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Button variant="outline" onClick={() => void profileQuery.refetch()}>
            Повторить
          </Button>
          <Link to="/vacancies/new" className={buttonVariants()}>
            Проверить вакансию
          </Link>
        </CardContent>
      </Card>
    )
  }

  const profile = profileQuery.data
  const canonicalTopics = profile.topics.filter((topic) => topic.status !== 'provisional')
  const provisionalTopics = profile.topics.filter((topic) => topic.status === 'provisional')
  const isEmpty = profile.topics.length === 0

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Профиль знаний</CardTitle>
          <CardDescription>
            Сначала загрузите резюме — AgentHR извлечёт навыки и оценит уровень по каждой
            теме от 0 до 100. Разрывы по конкретной вакансии смотрите на странице вакансии.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Link to="/vacancies/new" className={buttonVariants()}>
            Проверить вакансию
          </Link>
          {isEmpty ? null : <CreatePlanButton label="Построить план по профилю" />}
          <Button variant="outline" onClick={() => void profileQuery.refetch()}>
            Обновить
          </Button>
        </CardContent>
      </Card>

      {isEmpty ? (
        <Card>
          <CardHeader>
            <CardTitle>Профиль пока пуст</CardTitle>
            <CardDescription>
              Загрузите резюме на странице «Резюме». Навыки, темы и оценки появятся здесь.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Link to="/profile/resumes" className={buttonVariants()}>
              Загрузить резюме
            </Link>
          </CardContent>
        </Card>
      ) : (
        <>
          <CollapsibleCard
            title="Темы"
            description="Темы профиля: владение 0–100, уверенность и источник оценки."
            storageKey="profile-topics"
          >
            <div className="flex flex-col gap-5">
              {canonicalTopics.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  Подтверждённых тем пока нет — загрузите резюме.
                </p>
              ) : (
                canonicalTopics.map((topic) => (
                  <TopicRow key={topic.topic_id} topic={topic} />
                ))
              )}
            </div>
          </CollapsibleCard>

          {provisionalTopics.length > 0 ? (
            <CollapsibleCard
              title="Непроверенные темы"
              description="Созданы автоматически из новых навыков. Учитываются в покрытии, но не в подтверждённой готовности до ревью."
              storageKey="profile-provisional"
            >
              <div className="flex flex-col gap-5">
                {provisionalTopics.map((topic) => (
                  <TopicRow key={topic.topic_id} topic={topic} />
                ))}
              </div>
            </CollapsibleCard>
          ) : null}
        </>
      )}
    </div>
  )
}

function TopicRow({ topic }: { topic: ProfileTopic }) {
  const reviewOverdue =
    typeof topic.review_due_at === 'string' &&
    new Date(topic.review_due_at).getTime() < Date.now()
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{topic.topic_name}</span>
          {topic.status === 'provisional' ? (
            <Badge variant="secondary">на проверке</Badge>
          ) : null}
          {topic.category ? <Badge variant="outline">{topic.category}</Badge> : null}
          {typeof topic.verified_level === 'number' ? (
            <Badge variant="secondary">подтверждено {topic.verified_level}</Badge>
          ) : null}
        </div>
        <span className="text-sm tabular-nums">{topic.proficiency}%</span>
      </div>
      <Progress value={topic.proficiency} />
      <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
        <span>источник: {sourceLabel(topic.source)}</span>
        <span>·</span>
        <span>уверенность {Math.round(topic.confidence * 100)}%</span>
        {topic.confidence < 0.6 ? (
          <>
            <span>·</span>
            <Badge variant="outline">низкая уверенность</Badge>
          </>
        ) : null}
        {topic.last_assessed ? (
          <>
            <span>·</span>
            <span>{formatDate(topic.last_assessed)}</span>
          </>
        ) : null}
        {topic.review_due_at ? (
          <>
            <span>·</span>
            {reviewOverdue ? (
              <Badge variant="destructive">пора повторить</Badge>
            ) : (
              <span>повторить {formatDate(topic.review_due_at)}</span>
            )}
          </>
        ) : null}
      </div>
    </div>
  )
}
