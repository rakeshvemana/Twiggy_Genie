import { dishPhoto } from '../lib/photos'

interface DishPhotoProps {
  name: string
  /** Size and shape. */
  className?: string
}

/** Decorative: the dish's name is always written next to it. */
export function DishPhoto({ name, className = '' }: DishPhotoProps) {
  const url = dishPhoto(name)
  return url ? (
    <img src={url} alt="" loading="lazy" decoding="async" className={`shrink-0 bg-stone-100 object-cover ${className}`} />
  ) : (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center bg-leaf-100 text-xl font-semibold text-leaf-800 ${className}`}
    >
      {name.charAt(0)}
    </span>
  )
}
