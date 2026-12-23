const PREFIX = '#group='
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/

/** After the # so that it never reaches a web server's log. */
export const groupLink = (id: string) => `${location.origin}/${PREFIX}${id}`

export function groupInHash(hash: string): string | null {
  const id = hash.startsWith(PREFIX) ? hash.slice(PREFIX.length).toLowerCase() : ''
  return UUID.test(id) ? id : null
}
