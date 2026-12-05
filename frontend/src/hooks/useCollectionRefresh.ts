import { useEffect } from 'react'
import { apiFetch } from '@/utils/api'

/** Refetch a page while at least one asset has automatic collection turned on. */
export function useCollectionRefresh(reload: () => void) {
  useEffect(() => {
    let timer = 0
    let stop = false
    apiFetch('/api/v1/settings/collection/refresh')
      .then((data) => {
        const seconds = Number(data?.seconds || 0)
        if (stop || !data?.available || seconds <= 0) return
        timer = window.setInterval(reload, seconds * 1000)
      })
      .catch(() => {})
    return () => {
      stop = true
      if (timer) window.clearInterval(timer)
    }
  }, [reload])
}
