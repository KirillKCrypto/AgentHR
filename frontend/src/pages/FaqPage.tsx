import { Link } from 'react-router'

import { CollapsibleCard } from '@/components/CollapsibleCard'
import { buttonVariants } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'

export default function FaqPage() {
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Частые вопросы</CardTitle>
          <CardDescription>
            Как устроен AgentHR, что означают метрики и что делать на каждом экране.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          <Link to="/profile/resumes" className={buttonVariants()}>
            Загрузить резюме
          </Link>
          <Link to="/vacancies/new" className={buttonVariants({ variant: 'outline' })}>
            Проверить вакансию
          </Link>
          <Link to="/settings" className={buttonVariants({ variant: 'ghost' })}>
            Настроить LLM
          </Link>
        </CardContent>
      </Card>

      <CollapsibleCard
        id="faq-start"
        title="С чего начать"
        description="Короткий маршрут от пустого профиля до тренировочного интервью."
        storageKey="faq-start"
        defaultOpen={false}
      >
        <ol className="flex list-decimal flex-col gap-3 pl-5 text-sm">
          <li>
            Добавьте LLM-ключ в{' '}
            <Link to="/settings" className="underline underline-offset-4">
              настройках
            </Link>
            . Без него не работают извлечение навыков, генерация вопросов и оценка
            интервью.
          </li>
          <li>
            Загрузите резюме на странице{' '}
            <Link to="/profile/resumes" className="underline underline-offset-4">
              Профиль → Резюме
            </Link>
            . AgentHR извлечёт навыки и оценит темы от 0 до 100.
          </li>
          <li>
            Загрузите вакансию на странице{' '}
            <Link to="/vacancies/new" className="underline underline-offset-4">
              Вакансии → Новая вакансия
            </Link>
            . Появится готовность, разрывы и рекомендации.
          </li>
          <li>
            Постройте план подготовки из вакансии или профиля. В плане будут слабые
            и незатронутые темы.
          </li>
          <li>
            Пройдите тесты по темам плана. Результат подтверждает уровень навыка.
          </li>
          <li>
            Запустите интервью из вакансии или плана. После завершения откроется
            отчёт с сильными и слабыми темами.
          </li>
        </ol>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-pages"
        title="Страницы проекта"
        description="Что находится на каждом экране."
        storageKey="faq-pages"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>
            <strong>Дашборд</strong> — текущий прогресс, последнее интервью, план и
            следующий шаг.
          </p>
          <p>
            <strong>Вакансии</strong> — загрузка требований, готовность, разрывы,
            рекомендации и запуск интервью.
          </p>
          <p>
            <strong>Планы</strong> — темы подготовки, прогресс по тестам и переход к
            тренировке.
          </p>
          <p>
            <strong>Профиль</strong> — резюме, навыки по темам, тесты и разрывы.
            Профиль строится по активному резюме, но готовность можно посчитать по
            любому сохранённому резюме.
          </p>
          <p>
            <strong>Настройки</strong> — провайдер LLM, модель и API-ключ. Ключ
            хранится на сервере в зашифрованном виде.
          </p>
        </div>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-metrics"
        title="Метрики простыми словами"
        description="Что означают уровни, подтверждение и готовность."
        storageKey="faq-metrics"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>
            <strong>Уровень из резюме</strong> — самооценка навыка, 0–100. Это
            потенциальный уровень, а не доказанный.
          </p>
          <p>
            <strong>Подтверждённый уровень</strong> — результат теста или интервью.
            Он важнее резюме, когда нужно показать готовность.
          </p>
          <p>
            <strong>Готовность резюме</strong> — насколько выбранное резюме
            закрывает требования вакансии, без учёта тестов. Именно её сравнивают
            между резюме.
          </p>
          <p>
            <strong>Потенциальная готовность</strong> — насколько требования
            закрываются с учётом и резюме, и подтверждений. Может быть высокой даже
            без тестов.
          </p>
          <p>
            <strong>Подтверждённая готовность</strong> — то же самое, но только по
            тестам и интервью. Именно она нужна для статуса «готов».
          </p>
          <p>
            <strong>Блокеры</strong> — обязательные требования, которые не закрыты.
            Пока они есть, готовность ограничена.
          </p>
          <p>
            <strong>Резюме для оценки</strong> — на странице вакансии можно выбрать
            конкретное резюме и сравнить его с требованиями, не меняя активное.
          </p>
        </div>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-tests"
        title="Тесты"
        description="Сколько попыток, как считается балл и где смотреть разбор."
        storageKey="faq-tests"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>На тему даётся две попытки. В профиль и план идёт лучший результат.</p>
          <p>
            Вопросы разной сложности. Балл взвешивается по сложности: правильный
            ответ на сложный вопрос даёт больше. Уровень подтверждения ограничен
            самой сложной решённой задачей: 100 нельзя получить только на простых
            вопросах.
          </p>
          <p>
            Подробности теста можно скрыть кнопкой «Скрыть подробности»: останутся
            только балл и количество верных ответов.
          </p>
        </div>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-interview"
        title="Интервью и голос"
        description="Таймер, голосовой ввод и итоговый отчёт."
        storageKey="faq-interview"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>На вопрос даётся 5 минут. Ответ можно ввести текстом или голосом.</p>
          <p>
            Голосовой ввод отправляет аудио в STT-сервис GigaAM. Аудио не
            сохраняется в базе, в ответ попадает только распознанный текст.
          </p>
          <p>
            Если голосовая кнопка недоступна или сервис распознавания не отвечает,
            используйте текстовый ввод. Первый голосовой запрос после простоя может
            занять до минуты.
          </p>
        </div>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-llm"
        title="LLM-ключ и данные"
        description="Где хранится ключ и какие данные видит модель."
        storageKey="faq-llm"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>
            Каждый пользователь использует свой ключ LLM. Серверный ключ по
            умолчанию не используется.
          </p>
          <p>
            Ключ хранится в базе в зашифрованном виде и не возвращается в браузер.
            В интерфейсе видны только последние четыре символа.
          </p>
          <p>
            Резюме, вакансии, планы и результаты привязаны к аккаунту. Банк вопросов
            общий для всех пользователей.
          </p>
        </div>
      </CollapsibleCard>

      <CollapsibleCard
        id="faq-hosting"
        title="Хостинг и ограничения"
        description="Почему первый запрос иногда долгий и что делать при ошибке."
        storageKey="faq-hosting"
        defaultOpen={false}
      >
        <div className="flex flex-col gap-3 text-sm">
          <p>
            API работает на бесплатном тарифе и засыпает после простоя. Первый
            запрос может занять до минуты. Повторите действие.
          </p>
          <p>
            Ошибка «Сервис распознавания речи недоступен» относится к голосовому
            вводу. Текстовый ответ продолжает работать.
          </p>
          <p>
            Ошибка «LLM недоступна» означает проблему с ключом, моделью или
            провайдером. Проверьте ключ в настройках и баланс аккаунта.
          </p>
        </div>
      </CollapsibleCard>
    </div>
  )
}
