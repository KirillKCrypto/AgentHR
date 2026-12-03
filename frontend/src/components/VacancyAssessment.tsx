import { Link } from 'react-router'

import type { GapAnalysisRead, VacancyRead } from '@/api/client'
import { CollapsibleCard } from '@/components/CollapsibleCard'
import { CreatePlanButton } from '@/components/CreatePlanButton'
import {
  GapBlockers,
  GapConfirmationQueue,
  GapMetrics,
  GapRecommendations,
  GapTable,
} from '@/components/Gaps'
import { buttonVariants } from '@/components/ui/button'

export function VacancyAssessment({
  vacancy,
  gaps,
  hasProfile,
  token,
  onUnauthorized,
}: {
  vacancy: VacancyRead
  gaps: GapAnalysisRead
  hasProfile: boolean
  token: string
  onUnauthorized: () => void
}) {
  return (
    <div className="flex flex-col gap-6">
      <CollapsibleCard
        title="Оценка вакансии"
        description={`${vacancy.title ?? 'Без названия'}${vacancy.company ? ` · ${vacancy.company}` : ''}`}
        storageKey="vacancy-assessment"
      >
        <div className="flex flex-col gap-4">
          {hasProfile ? (
            <GapMetrics gaps={gaps} />
          ) : (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-muted-foreground">
                Профиль пуст — сравнить требования не с чем. Загрузите резюме, и оценка
                появится на этой странице.
              </p>
              <div>
                <Link to="/profile/resumes" className={buttonVariants()}>
                  Загрузить резюме
                </Link>
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={`/profile/skills?vacancy=${vacancy.id}`}
              className={buttonVariants({ variant: 'outline' })}
            >
              Открыть профиль знаний
            </Link>
            <CreatePlanButton vacancyId={vacancy.id} />
          </div>
        </div>
      </CollapsibleCard>

      {hasProfile ? (
        <>
          <GapBlockers items={gaps.blockers} />
          <GapConfirmationQueue
            items={gaps.confirmation_queue}
            token={token}
            onUnauthorized={onUnauthorized}
          />
          <GapRecommendations items={gaps.recommendations} />
        </>
      ) : null}

      <CollapsibleCard
        title="Требования и уровень"
        description="Требуется — уровень из вакансии, в профиле — ваш коэффициент, разрыв — чего не хватает."
        storageKey="vacancy-requirements"
      >
        <GapTable items={gaps.items} />
      </CollapsibleCard>
    </div>
  )
}
