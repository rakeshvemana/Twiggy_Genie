import { useCallback, useEffect, useState } from 'react'
import type { Shop } from '../services/shop'
import type { Group } from '../types/shop'

const POLL_MS = 4000

/** The host's group order, refreshed while it runs. `onChange` hears about friends' changes. */
export function useGroup(shop: Shop, onChange: () => void) {
  const [group, setGroup] = useState<Group | null>(null)

  const refresh = useCallback(() => {
    shop.group().then(
      (latest) => {
        setGroup((now) => (JSON.stringify(now) === JSON.stringify(latest) ? now : latest))
      },
      () => undefined, // the next refresh tries again
    )
  }, [shop])

  useEffect(refresh, [refresh])

  const running = group !== null
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => {
      if (!document.hidden) refresh()
    }, POLL_MS)
    return () => {
      clearInterval(timer)
    }
  }, [running, refresh])

  useEffect(() => {
    if (group) onChange()
  }, [group, onChange])

  return { group, refresh }
}
