import { useCallback, useEffect, useState } from 'react'
import { ShopError, type Shop } from '../services/shop'
import type { Order } from '../types/shop'

const RETRY_MS = 3000

const isFinished = (order: Order) => order.status === 'DELIVERED' || order.status === 'CANCELLED'

/**
 * The user's recent orders, kept up to date by one stream. The backend ends the stream when no
 * order is on its way, so `follow` starts a new one after anything that may have added an order.
 */
export function useOrders(shop: Shop) {
  const [orders, setOrders] = useState<Order[] | null>(null)
  const [run, setRun] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let retry: ReturnType<typeof setTimeout> | undefined

    async function listen(): Promise<void> {
      let latest: Order[] = []
      try {
        for await (const update of shop.followOrders(signal)) {
          latest = update.orders
          setOrders(latest)
        }
        if (latest.every(isFinished)) return
      } catch (error) {
        // Any error but a lost connection would only repeat itself.
        if (error instanceof ShopError && error.code !== 'network') return
      }
      if (signal.aborted) return
      retry = setTimeout(() => {
        void listen()
      }, RETRY_MS)
    }
    void listen()
    return () => {
      controller.abort()
      clearTimeout(retry)
    }
  }, [shop, run])

  const follow = useCallback(() => {
    setRun((n) => n + 1)
  }, [])
  return { orders, follow }
}
