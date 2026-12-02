import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError } from '@/api/client'
import { getHomeLayout, putHomeLayout, type HomeLayoutResult } from '@/api/homeLayout'
import { useAuth } from '@/contexts/AuthContext'
import {
  cloneHomeLayout,
  createDefaultHomeLayout,
  isHomeLayoutConfig,
  type HomeLayoutConfig,
} from './homeLayout'

type DraftUpdater = (config: HomeLayoutConfig) => HomeLayoutConfig

export function useHomeLayout() {
  const auth = useAuth()
  const queryClient = useQueryClient()
  const authScope = auth.authEnabled ? auth.username ?? 'unidentified' : 'shared-admin'
  const canRead = !auth.isLoading && auth.isAuthenticated
    && (!auth.authEnabled || Boolean(auth.username))
    && auth.role !== 'visitor' && auth.username !== 'anonymous'
  const queryKey = ['home-layout', authScope] as const
  const query = useQuery({
    queryKey,
    queryFn: getHomeLayout,
    enabled: canRead,
    retry: 1,
  })
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState<HomeLayoutConfig | null>(null)
  const [conflict, setConflict] = useState(false)
  const [actionError, setActionError] = useState('')

  useEffect(() => {
    setEditing(false)
    setDraft(null)
    setConflict(false)
    setActionError('')
  }, [authScope])

  const unsupported = Boolean(query.data?.config && !isHomeLayoutConfig(query.data.config))
  const serverConfig = query.data?.config && isHomeLayoutConfig(query.data.config)
    ? query.data.config
    : null
  const fallback = useMemo(() => createDefaultHomeLayout(), [])
  const displayedConfig = editing && draft ? draft : serverConfig ?? fallback
  const requiresLogin = !auth.isLoading && !canRead
  const loadFailed = canRead && (query.isError || unsupported)
  const canEdit = canRead && query.isSuccess && !query.isError && !unsupported

  const mutation = useMutation({
    mutationFn: ({ expectedRevision, config }: { expectedRevision: number; config: HomeLayoutConfig }) =>
      putHomeLayout(expectedRevision, config),
    retry: false,
    onSuccess: (result) => {
      queryClient.setQueryData<HomeLayoutResult>(queryKey, result)
      setEditing(false)
      setDraft(null)
      setConflict(false)
      setActionError('')
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) {
        setConflict(true)
        setActionError('')
      } else {
        setActionError(error instanceof Error ? error.message : '布局保存失败，请稍后重试')
      }
    },
  })

  function beginEdit() {
    if (requiresLogin) {
      window.dispatchEvent(new Event('bondsense-open-login'))
      return
    }
    if (!canEdit || mutation.isPending) return
    setDraft(cloneHomeLayout(serverConfig ?? fallback))
    setEditing(true)
    setConflict(false)
    setActionError('')
  }

  function cancelEdit() {
    setEditing(false)
    setDraft(null)
    setConflict(false)
    setActionError('')
    mutation.reset()
  }

  function updateDraft(updater: DraftUpdater) {
    if (!editing) return
    setDraft((current) => current ? updater(current) : current)
    setConflict(false)
    setActionError('')
  }

  function resetDraft() {
    if (!editing) return
    setDraft(createDefaultHomeLayout())
    setConflict(false)
    setActionError('')
  }

  function save() {
    if (!editing || !draft || !query.data || !canEdit || mutation.isPending) return
    setConflict(false)
    setActionError('')
    mutation.mutate({ expectedRevision: query.data.revision, config: draft })
  }

  async function reloadLatest() {
    setConflict(false)
    setActionError('')
    setEditing(false)
    setDraft(null)
    mutation.reset()
    await query.refetch()
  }

  async function overwriteWithDraft() {
    if (!draft || !canRead) return
    setActionError('')
    const latest = await query.refetch()
    const result = latest.data
    if (!result || (result.config && !isHomeLayoutConfig(result.config))) {
      setActionError('最新布局读取失败，草稿仍保留，请稍后重试')
      return
    }
    mutation.mutate({ expectedRevision: result.revision, config: draft })
  }

  return {
    config: displayedConfig,
    editing,
    dirty: Boolean(editing && draft && JSON.stringify(draft) !== JSON.stringify(serverConfig ?? fallback)),
    requiresLogin,
    isLoading: auth.isLoading || (canRead && query.isLoading),
    loadFailed,
    unsupported,
    canEdit,
    conflict,
    actionError,
    isSaving: mutation.isPending,
    beginEdit,
    cancelEdit,
    updateDraft,
    resetDraft,
    save,
    reloadLatest,
    overwriteWithDraft,
    retryLoad: query.refetch,
  }
}
