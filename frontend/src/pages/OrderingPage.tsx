import { useCallback, useEffect, useState } from 'react'
import { CartPanel } from '../components/CartPanel'
import { ChatPanel } from '../components/ChatPanel'
import { Logo } from '../components/Logo'
import { OrderCard } from '../components/OrderCard'
import { ProfileDialog } from '../components/ProfileDialog'
import { Button, ErrorNote } from '../components/ui'
import { useGenie } from '../hooks/useGenie'
import { useOrders } from '../hooks/useOrders'
import { errorText, type Shop } from '../services/shop'
import type { Account, Cart } from '../types/shop'

type Tab = 'chat' | 'cart' | 'orders'

interface OrderingPageProps {
  shop: Shop
  onLogOut: () => void
}

/** The signed-in app. Wide screens show the chat beside the cart and orders, phones show one tab. */
export function OrderingPage({ shop, onLogOut }: OrderingPageProps) {
  const [account, setAccount] = useState<Account | null>(null)
  const [cart, setCart] = useState<Cart | null>(null)
  const { orders, follow } = useOrders(shop)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [tab, setTab] = useState<Tab>('chat')

  const refresh = useCallback(() => {
    Promise.all([shop.account(), shop.cart()])
      .then(([latestAccount, latestCart]) => {
        setAccount(latestAccount)
        setCart(latestCart)
        setError(null)
      })
      .catch((reason: unknown) => {
        setError(errorText(reason))
      })
  }, [shop])
  useEffect(refresh, [refresh])

  const settle = () => {
    refresh()
    follow()
  }
  const genie = useGenie(shop, { onCart: setCart, onSettled: settle })
  const count = cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0
  const tabs: [Tab, string][] = [
    ['chat', 'Chat'],
    ['cart', count ? `Cart (${count})` : 'Cart'],
    ['orders', 'Orders'],
  ]
  const only = (name: Tab) => (tab === name ? '' : 'max-lg:hidden')

  return (
    <div className="flex h-dvh flex-col bg-white text-stone-800">
      <header className="flex items-center justify-between gap-2 border-b border-stone-200 px-4 py-2.5 sm:px-6">
        <Logo compact />
        <div className="flex items-center">
          {account && (
            <span className="mr-2 text-sm text-stone-500 max-md:hidden">
              Delivering in {account.profile.city}
            </span>
          )}
          <Button look="quiet" className="px-2.5 sm:px-4" disabled={genie.phase === 'busy'} onClick={genie.startOver}>
            New chat
          </Button>
          <Button
            look="quiet"
            className="px-2.5 sm:px-4"
            disabled={!account}
            onClick={() => {
              setEditing(true)
            }}
          >
            Profile
          </Button>
          <Button look="quiet" className="px-2.5 sm:px-4" onClick={onLogOut}>
            Log out
          </Button>
        </div>
      </header>

      <nav aria-label="Sections" className="grid grid-cols-3 border-b border-stone-200 lg:hidden">
        {tabs.map(([name, label]) => (
          <button
            key={name}
            type="button"
            aria-current={tab === name ? 'page' : undefined}
            className="border-b-2 border-transparent py-3 text-sm font-medium text-stone-600 focus-visible:outline-2 focus-visible:outline-orange-700 aria-[current=page]:border-orange-700 aria-[current=page]:text-stone-900"
            onClick={() => {
              setTab(name)
            }}
          >
            {label}
          </button>
        ))}
      </nav>

      <main className="flex min-h-0 flex-1">
        <section aria-label="Chat" className={`flex min-w-0 flex-1 flex-col ${only('chat')}`}>
          <ChatPanel genie={genie} shop={shop} orders={orders} onOrderChange={follow} />
        </section>
        <aside
          className={`min-h-0 overflow-y-auto border-stone-200 p-5 max-lg:flex-1 lg:w-96 lg:border-l ${tab === 'chat' ? 'max-lg:hidden' : ''}`}
        >
          {error && <ErrorNote>{error}</ErrorNote>}
          <section aria-label="Cart" className={only('cart')}>
            <h2 className="mb-3 text-lg font-semibold text-stone-900">Cart</h2>
            <CartPanel shop={shop} cart={cart} locked={genie.phase === 'busy'} onChange={setCart} />
          </section>
          <section aria-label="Orders" className={`lg:mt-8 ${only('orders')}`}>
            <h2 className="mb-3 text-lg font-semibold text-stone-900">Orders</h2>
            {orders?.length === 0 && <p className="text-sm text-stone-600">Your orders will appear here.</p>}
            <div className="space-y-3">
              {orders?.map((order) => (
                <OrderCard key={order.order_id} shop={shop} order={order} onChange={follow} />
              ))}
            </div>
          </section>
        </aside>
      </main>

      {editing && account && (
        <ProfileDialog
          shop={shop}
          account={account}
          onSaved={(saved) => {
            setAccount(saved)
            refresh()
          }}
          onClose={() => {
            setEditing(false)
          }}
        />
      )}
    </div>
  )
}
