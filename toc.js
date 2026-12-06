// On this page: marks the section being read, keeps its entry in sight, and holds a
// clicked entry until the scroll it started ends.
// A block of its own: the home page's main.js shares the scripts' global names.
{
  const links = [...document.querySelectorAll('.toc a[href^="#"]')]
  const sections = [...new Set(links.map(a => a.hash.slice(1)))]
    .map(id => document.getElementById(id))
    .filter(Boolean)
  const side = document.querySelector('.toc-side')

  if (sections.length) {
    let clicked = null
    let settle = null

    const mark = id => {
      for (const a of links) {
        if (a.hash === `#${id}`) a.setAttribute('aria-current', 'location')
        else a.removeAttribute('aria-current')
      }
      const entry = side?.querySelector('a[aria-current]')
      if (!entry || side.scrollHeight <= side.clientHeight) return
      const box = side.getBoundingClientRect()
      const at = entry.getBoundingClientRect()
      if (at.top < box.top) side.scrollTop -= box.top - at.top
      else if (at.bottom > box.bottom) side.scrollTop += at.bottom - box.bottom
    }

    const reading = () => {
      const root = document.documentElement
      if (scrollY + innerHeight >= root.scrollHeight - 2) return sections.at(-1).id
      const line = (parseFloat(getComputedStyle(root).scrollPaddingTop) || 0) + innerHeight * 0.15
      let found = null
      for (const section of sections) {
        if (section.getBoundingClientRect().top > line) break
        found = section.id
      }
      return found
    }

    let queued = false
    const follow = () => {
      if (queued) return
      queued = true
      requestAnimationFrame(() => {
        queued = false
        if (clicked) {
          clearTimeout(settle)
          settle = setTimeout(() => { clicked = null }, 200)
          return
        }
        mark(reading())
      })
    }

    for (const a of links) {
      a.addEventListener('click', () => {
        clicked = a.hash.slice(1)
        mark(clicked)
        clearTimeout(settle)
        settle = setTimeout(() => { clicked = null }, 1000)
        a.closest('details')?.removeAttribute('open')
      })
    }
    for (const event of ['wheel', 'touchstart', 'keydown']) {
      addEventListener(event, () => { clicked = null }, { passive: true })
    }
    addEventListener('scroll', follow, { passive: true })
    addEventListener('resize', follow)
    mark(location.hash && sections.some(s => `#${s.id}` === location.hash) ? location.hash.slice(1) : reading())
  }
}
