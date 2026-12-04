for (const button of document.querySelectorAll('.copy')) {
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(button.dataset.copy)
    } catch {
      return
    }
    button.textContent = 'Copied'
    button.dataset.done = ''
    setTimeout(() => {
      button.textContent = 'Copy'
      delete button.dataset.done
    }, 1600)
  })
}

const tabs = new Map(
  [...document.querySelectorAll('.tabbar nav a')].map(a => [a.hash.slice(1), a]),
)
const showing = new Set()
const select = id => {
  for (const [key, tab] of tabs) {
    if (key === id) tab.setAttribute('aria-current', 'true')
    else tab.removeAttribute('aria-current')
  }
}
const watcher = new IntersectionObserver(
  entries => {
    for (const entry of entries) {
      if (entry.isIntersecting) showing.add(entry.target.id)
      else showing.delete(entry.target.id)
    }
    const first = [...tabs.keys()].find(id => showing.has(id))
    if (first) select(first)
  },
  { rootMargin: '-30% 0px -60% 0px' },
)
for (const id of tabs.keys()) {
  const section = document.getElementById(id)
  if (section) watcher.observe(section)
}

const video = document.querySelector('.demo video')
if (video && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) video.play().catch(() => {})
    else video.pause()
  }, { threshold: 0.4 }).observe(video)
}
