import type { InterviewReportRead } from '@/api/client'
import { Badge } from '@/components/ui/badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Progress } from '@/components/ui/progress'
import { formatDate } from '@/lib/labels'

type RoadmapData = NonNullable<InterviewReportRead['roadmap']>
type RoadmapItem = RoadmapData['phases'][number]['items'][number]

const STATUS_LABELS: Record<string, string> = {
  done: 'готово',
  in_progress: 'в работе',
  stale: 'пора повторить',
  not_started: 'не начато',
}

const FORMAT_LABELS: Record<string, string> = {
  course: 'курс',
  video: 'видео',
  docs: 'документация',
  book: 'книга',
  search: 'поиск',
}

function statusVariant(status: string): 'default' | 'secondary' | 'destructive' | 'outline' {
  if (status === 'done') {
    return 'default'
  }
  if (status === 'in_progress') {
    return 'secondary'
  }
  if (status === 'stale') {
    return 'destructive'
  }
  return 'outline'
}

function hours(min: number, max: number): string {
  return min === max ? `${min} ч` : `${min}–${max} ч`
}

export function Roadmap({ roadmap }: { roadmap: RoadmapData }) {
  const progress = roadmap.progress_total
    ? Math.round((roadmap.progress_done / roadmap.progress_total) * 100)
    : 0

  return (
    <Card>
      <CardHeader>
        <CardTitle>Roadmap подготовки</CardTitle>
        <CardDescription>
          {roadmap.summary}
          {roadmap.recalculated_at
            ? ` Обновлено ${formatDate(roadmap.recalculated_at)}.`
            : ''}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="grid gap-3 sm:grid-cols-4">
          <Metric label="Цель" value={roadmap.target_level} />
          <Metric
            label="Осталось"
            value={hours(roadmap.remaining_hours_min, roadmap.remaining_hours_max)}
          />
          <Metric
            label="Срок"
            value={
              roadmap.remaining_weeks_min === roadmap.remaining_weeks_max
                ? `${roadmap.remaining_weeks_min} нед.`
                : `${roadmap.remaining_weeks_min}–${roadmap.remaining_weeks_max} нед.`
            }
          />
          <Metric
            label="Выполнено"
            value={`${roadmap.progress_done} из ${roadmap.progress_total}`}
          />
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2 text-sm">
            <span className="text-muted-foreground">Прогресс roadmap</span>
            <span className="tabular-nums">{progress}%</span>
          </div>
          <Progress value={progress} />
        </div>

        <div className="rounded-md border bg-muted/30 p-3 text-sm">
          <span className="font-medium">Следующий шаг: </span>
          {roadmap.next_action}
        </div>

        {roadmap.phases.map((phase) => (
          <div key={phase.key} className="flex flex-col gap-3">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-medium">{phase.title}</h3>
                <Badge variant="outline">
                  {phase.weeks_min === phase.weeks_max
                    ? `${phase.weeks_min} нед.`
                    : `${phase.weeks_min}–${phase.weeks_max} нед.`}
                </Badge>
              </div>
              <p className="text-xs text-muted-foreground">{phase.goal}</p>
            </div>
            {phase.items.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Все темы этой фазы закрыты или фаза нужна для финальной проверки.
              </p>
            ) : (
              phase.items.map((item) => <RoadmapItemCard key={item.topic_key} item={item} />)
            )}
          </div>
        ))}
      </CardContent>
    </Card>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border p-3">
      <span className="block text-xs text-muted-foreground">{label}</span>
      <span className="text-lg font-medium">{value}</span>
    </div>
  )
}

function RoadmapItemCard({ item }: { item: RoadmapItem }) {
  const done = item.status === 'done'
  return (
    <div
      className={
        done
          ? 'flex flex-col gap-3 rounded-md border p-3 opacity-60'
          : 'flex flex-col gap-3 rounded-md border p-3'
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{item.topic_name}</span>
          <Badge variant={statusVariant(item.status)}>
            {STATUS_LABELS[item.status] ?? item.status}
          </Badge>
          {typeof item.score === 'number' ? (
            <span className="text-xs text-muted-foreground">оценка {Math.round(item.score)}</span>
          ) : (
            <span className="text-xs text-muted-foreground">не проверялось</span>
          )}
        </div>
        <span className="text-xs text-muted-foreground">
          {item.current_level}/{item.target_level} · {hours(item.hours_min, item.hours_max)}
        </span>
      </div>

      {item.why ? (
        <p className="text-sm text-muted-foreground">
          <span className="font-medium text-foreground">Почему это в плане: </span>
          {item.why}
        </p>
      ) : (
        <p className="text-sm text-muted-foreground">{item.reason}</p>
      )}

      {item.focus.length > 0 ? (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Что изучить
          </span>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
            {item.focus.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {item.check ? (
        <p className="text-sm">
          <span className="font-medium">Как проверить: </span>
          {item.check}
        </p>
      ) : null}

      {item.courses.length > 0 ? (
        <div className="flex flex-col gap-2">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Курсы и материалы
          </span>
          {item.courses.map((course) => (
            <a
              key={course.url}
              href={course.url}
              target="_blank"
              rel="noreferrer"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border p-2 text-sm transition-colors hover:bg-muted/50"
            >
              <span>
                <span className="font-medium">{course.title}</span>
                <span className="text-muted-foreground"> · {course.provider}</span>
              </span>
              <span className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
                <Badge variant="outline">{FORMAT_LABELS[course.format] ?? course.format}</Badge>
                <Badge variant="outline">{course.language === 'ru' ? 'RU' : 'EN'}</Badge>
                <Badge variant={course.free ? 'secondary' : 'outline'}>
                  {course.free ? 'бесплатно' : 'платно'}
                </Badge>
                {!course.verified ? <Badge variant="secondary">автоподбор</Badge> : null}
                <span>{course.hours} ч</span>
              </span>
            </a>
          ))}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Курс не подобран.</p>
      )}

      {item.documentation_url ? (
        <a
          href={item.documentation_url}
          target="_blank"
          rel="noreferrer"
          className="text-sm underline underline-offset-4"
        >
          Документация по теме
        </a>
      ) : null}

      <span className="text-xs text-muted-foreground">{item.success_criteria}</span>
    </div>
  )
}
