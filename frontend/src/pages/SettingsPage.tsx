import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import {
  ApiError,
  deleteLlmSettings,
  fetchLlmSettings,
  saveLlmSettings,
  testLlmSettings,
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { errorMessage } from '@/lib/errors'
import { formatDate } from '@/lib/labels'
import { useAuthToken } from '@/lib/useAuthToken'

type Provider = 'deepseek' | 'openai'

const PRESETS: Record<Provider, { label: string; model: string; baseUrl: string }> = {
  deepseek: {
    label: 'DeepSeek',
    model: 'deepseek-chat',
    baseUrl: 'https://api.deepseek.com',
  },
  openai: {
    label: 'OpenAI',
    model: 'gpt-4o-mini',
    baseUrl: 'https://api.openai.com/v1',
  },
}

export default function SettingsPage() {
  const queryClient = useQueryClient()
  const { token, expire } = useAuthToken()
  const [provider, setProvider] = useState<Provider>('deepseek')
  const [model, setModel] = useState(PRESETS.deepseek.model)
  const [apiKey, setApiKey] = useState('')
  const [busy, setBusy] = useState(false)
  const [testing, setTesting] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const settingsQuery = useQuery({
    queryKey: ['llm-settings', token],
    queryFn: () => fetchLlmSettings(token as string),
    enabled: token !== null,
    retry: false,
  })

  useEffect(() => {
    if (settingsQuery.error instanceof ApiError && settingsQuery.error.status === 401) {
      expire()
    }
  }, [settingsQuery.error, expire])

  useEffect(() => {
    const data = settingsQuery.data
    if (!data?.configured) {
      return
    }
    const configuredProvider = data.provider === 'openai' ? 'openai' : 'deepseek'
    setProvider(configuredProvider)
    setModel(data.model ?? PRESETS[configuredProvider].model)
  }, [settingsQuery.data])

  async function refresh() {
    await queryClient.invalidateQueries({ queryKey: ['llm-settings'] })
  }

  async function save() {
    if (token === null) {
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await saveLlmSettings(
        {
          provider,
          model: model.trim() || PRESETS[provider].model,
          api_key: apiKey.trim() || null,
        },
        token,
      )
      setApiKey('')
      setNotice('Настройки сохранены. Проверьте ключ.')
      await refresh()
    } catch (value) {
      if (value instanceof ApiError && value.status === 401) {
        expire()
        return
      }
      setError(errorMessage(value))
    } finally {
      setBusy(false)
    }
  }

  async function test() {
    if (token === null) {
      return
    }
    setTesting(true)
    setError(null)
    setNotice(null)
    try {
      const result = await testLlmSettings(token)
      if (result.ok) {
        setNotice(`Ключ работает. Ответ за ${result.latency_ms ?? 0} мс.`)
      } else {
        setError(result.error ?? 'Ключ не прошёл проверку.')
      }
      await refresh()
    } catch (value) {
      if (value instanceof ApiError && value.status === 401) {
        expire()
        return
      }
      setError(errorMessage(value))
    } finally {
      setTesting(false)
    }
  }

  async function remove() {
    if (token === null) {
      return
    }
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await deleteLlmSettings(token)
      setConfirmDelete(false)
      setApiKey('')
      setNotice('Ключ удалён.')
      await refresh()
    } catch (value) {
      if (value instanceof ApiError && value.status === 401) {
        expire()
        return
      }
      setError(errorMessage(value))
    } finally {
      setBusy(false)
    }
  }

  if (token === null) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Настройки</CardTitle>
          <CardDescription>Войдите, чтобы настроить LLM-ключ.</CardDescription>
        </CardHeader>
        <CardContent>
          <Link to="/login" className={buttonVariants()}>
            Войти
          </Link>
        </CardContent>
      </Card>
    )
  }

  const settings = settingsQuery.data

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>LLM для генерации</CardTitle>
            {settings?.configured ? <Badge>настроен</Badge> : <Badge variant="outline">нет ключа</Badge>}
          </div>
          <CardDescription>
            Ключ используется только для ваших запросов и хранится на сервере в
            зашифрованном виде.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {settings?.configured ? (
            <div className="flex flex-wrap gap-3 rounded-md border bg-muted/30 p-3 text-sm">
              <span>Ключ: …{settings.key_hint}</span>
              <span>Модель: {settings.model}</span>
              {settings.last_validated_at ? (
                <span>Проверен: {formatDate(settings.last_validated_at)}</span>
              ) : (
                <span>Ключ ещё не проверялся</span>
              )}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              Без ключа не работают генерация тестов, извлечение навыков и оценка
              интервью.
            </p>
          )}

          <div className="flex flex-col gap-2">
            <Label>Провайдер</Label>
            <div className="flex flex-wrap gap-2">
              {(Object.keys(PRESETS) as Provider[]).map((key) => (
                <Button
                  key={key}
                  type="button"
                  size="sm"
                  variant={provider === key ? 'default' : 'outline'}
                  onClick={() => {
                    setProvider(key)
                    setModel(PRESETS[key].model)
                  }}
                >
                  {PRESETS[key].label}
                </Button>
              ))}
            </div>
            <span className="text-xs text-muted-foreground">
              API: {PRESETS[provider].baseUrl}
            </span>
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="llm-model">Модель</Label>
            <Input
              id="llm-model"
              value={model}
              onChange={(event) => setModel(event.target.value)}
              placeholder={PRESETS[provider].model}
            />
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="llm-key">
              {settings?.configured ? 'Новый API-ключ' : 'API-ключ'}
            </Label>
            <Input
              id="llm-key"
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={
                settings?.configured
                  ? 'Оставьте пустым, чтобы сохранить текущий ключ'
                  : 'sk-...'
              }
            />
            <span className="text-xs text-muted-foreground">
              Ключ не отображается после сохранения.
            </span>
          </div>

          {error ? <p className="text-sm text-destructive">{error}</p> : null}
          {notice ? <p className="text-sm text-muted-foreground">{notice}</p> : null}

          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={() => void save()} disabled={busy || testing}>
              {busy ? 'Сохраняем…' : 'Сохранить'}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => void test()}
              disabled={busy || testing || !settings?.configured}
            >
              {testing ? 'Проверяем…' : 'Проверить ключ'}
            </Button>
            {settings?.configured ? (
              confirmDelete ? (
                <>
                  <Button
                    type="button"
                    variant="destructive"
                    onClick={() => void remove()}
                    disabled={busy || testing}
                  >
                    Подтвердить удаление
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => setConfirmDelete(false)}
                    disabled={busy || testing}
                  >
                    Отмена
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => setConfirmDelete(true)}
                  disabled={busy || testing}
                >
                  Удалить ключ
                </Button>
              )
            ) : null}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
