import { useState } from 'react'
import { Icon } from './Icon'
import { Button } from './ui'

/** A line of text to copy. It stays on screen, so it can also be copied by hand. */
export function CopyRow({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex gap-2 rounded-3xl bg-white p-2 pl-5 text-stone-800 max-sm:flex-col max-sm:p-4 sm:items-center">
      <code className="min-w-0 flex-1 font-mono text-sm break-all">{text}</code>
      <Button
        className="shrink-0"
        onClick={() => {
          void navigator.clipboard.writeText(text).then(
            () => {
              setCopied(true)
            },
            () => undefined,
          )
        }}
      >
        <Icon name={copied ? 'check' : 'copy'} className="mr-2 size-4" />
        {copied ? 'Copied' : label}
      </Button>
    </div>
  )
}
