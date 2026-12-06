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
  [...document.querySelectorAll('.bar nav a[href^="#"]')].map(a => [a.hash.slice(1), a]),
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
    const first = sections.find(section => showing.has(section.id))
    if (first) select(first.id)
  },
  { rootMargin: '-30% 0px -60% 0px' },
)
const sections = [...document.querySelectorAll('main > section[id]')]
for (const section of sections) watcher.observe(section)

const video = document.querySelector('.demo video')
if (video && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting) video.play().catch(() => {})
    else video.pause()
  }, { threshold: 0.4 }).observe(video)
}

// The band, played as cc-ghostty draws it under a Claude Code prompt.
const band = document.querySelector('.band-demo')
if (band) {
  const NAMES = ['web', 'api', 'docs', 'design']
  const TALK = {
    web: '<p class="you">Make the checkout page responsive.</p><p class="ok">● Done: the checkout page fits from 320 px up.</p>',
    question: '<p class="you">Add pagination to /orders.</p><p class="q">● Keep the old unpaginated route for the mobile app?</p><ol><li class="on">1. Yes, until the next release</li><li>2. No, remove it</li></ol>',
    api: '<p class="you">Add pagination to /orders.</p><p class="busy">● Running the tests… 128 passed</p>',
    docs: '<p class="you">Write the changelog for 2.4.</p><p class="busy">● Reading the merged pull requests…</p>',
    design: '<p class="you">Move the colors to design tokens.</p><p class="ok">● Done: 42 colors, now tokens.</p>',
  }
  const W = 'working'
  const STEPS = [
    { states: ['done', W, W, W], shown: 0, talk: 'web', ms: 2600 },
    { states: ['done', 'waiting', W, W], shown: 0, talk: 'web', ms: 2400 },
    { states: ['done', 'waiting', W, W], shown: 1, talk: 'question', keys: ['Ctrl', '↑'], ms: 3000 },
    { states: ['done', W, W, W], shown: 0, talk: 'web', keys: ['Enter'], ms: 2400 },
    { states: ['done', W, W, W], shown: 1, talk: 'api', keys: ['Ctrl', '↓'], ms: 2400 },
    { states: ['done', W, W, W], shown: 2, talk: 'docs', keys: ['Ctrl', '↓'], ms: 2200 },
    { states: ['done', W, W, 'done'], shown: 2, talk: 'docs', ms: 2000, rings: 3 },
    { states: ['done', W, W, 'done'], shown: 3, talk: 'design', keys: ['Ctrl', '→'], ms: 3000 },
  ]
  const COLORS = { waiting: 'asks', done: 'done-color', working: 'works' }
  const tabs = band.querySelector('.mini-tabs')
  const talk = band.querySelector('.mini-talk')
  const walk = band.querySelector('.walk')
  const tally = band.querySelector('.tally')
  const pressed = band.querySelector('.pressed')
  const span = (cls, text) => `<span class="${cls}">${text}</span>`
  const draw = step => {
    const { states, shown } = step
    const n = NAMES.length
    tabs.innerHTML = NAMES.map((name, i) => {
      const bell = (states[i] === 'waiting' || step.rings === i) && i !== shown ? '🔔 ' : ''
      return `<span class="${i === shown ? 'on' : ''}">${bell}${name}</span>`
    }).join('')
    talk.innerHTML = TALK[step.talk]
    walk.innerHTML = `(Ctrl ←) ◀ ${NAMES[(shown + n - 1) % n]}  <b>${NAMES[shown]}</b>  ${NAMES[(shown + 1) % n]} ▶ (Ctrl →)`
    const busy = states.filter(s => s === W || s === 'waiting').length
    const asking = NAMES.filter((_, i) => states[i] === 'waiting' && i !== shown)
    const dots = states.map((s, i) => span(`dot ${COLORS[s]}${i === shown ? ' own' : s === 'done' ? ' dotted' : ''}`, '')).join('')
    tally.innerHTML =
      (busy >= 2 ? `${span('works', `${busy} sessions working`)} (Ctrl ↓)${asking.length ? ' · ' : '  '}` : '') +
      (asking.length ? `${span('asks', `? ${asking.join(', ')}`)} (Ctrl ↑)  ` : '') +
      dots
    pressed.innerHTML = (step.keys ?? []).map(k => `<kbd>${k}</kbd>`).join('')
    pressed.classList.toggle('on', Boolean(step.keys))
    clearTimeout(pressed.fading)
    if (step.keys) pressed.fading = setTimeout(() => pressed.classList.remove('on'), 1200)
  }
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
    draw(STEPS[1])
  } else {
    let at = 0
    let timer = null
    let stopped = false
    let inView = false
    const play = () => {
      draw(STEPS[at])
      timer = setTimeout(() => {
        at = (at + 1) % STEPS.length
        play()
      }, STEPS[at].ms)
    }
    const halt = () => {
      clearTimeout(timer)
      timer = null
    }
    const toggle = document.createElement('button')
    toggle.type = 'button'
    toggle.className = 'pause'
    toggle.textContent = 'Pause the demo'
    toggle.addEventListener('click', () => {
      stopped = !stopped
      toggle.textContent = stopped ? 'Play the demo' : 'Pause the demo'
      if (stopped) halt()
      else if (inView && timer === null) play()
    })
    band.after(toggle)
    draw(STEPS[0])
    new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting
      if (inView && timer === null && !stopped) play()
      else if (!inView && timer !== null) halt()
    }, { threshold: 0.3 }).observe(band)
  }
}
