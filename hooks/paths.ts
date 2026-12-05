/* Paths as text: nothing here looks at the disk. */

export const basename = (path: string) => path.replace(/\/+$/, '').split('/').pop() ?? path

export const dirname = (path: string) => path.slice(0, path.lastIndexOf('/')) || '/'

/** `path` from `base`, without `.` and `..`: `../api` from a repository is no path
 * inside it. */
export function joinPath(base: string, path: string): string {
  const parts: string[] = []
  for (const part of (path.startsWith('/') ? path : `${base}/${path}`).split('/')) {
    if (part === '..') parts.pop()
    else if (part && part !== '.') parts.push(part)
  }
  return `/${parts.join('/')}`
}
