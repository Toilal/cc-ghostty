# cc-ghostty demo: Brewly

Three small repositories of a made-up coffee ordering app, to show cc-ghostty in a short
video.

| Project  | What it is                                        |
|----------|---------------------------------------------------|
| `api`    | HTTP API (Python standard library): menu, orders  |
| `web`    | Ordering page (HTML/JS), calls the `api`          |
| `design` | Design system: CSS color tokens, button component |

Their sources live in `projects/`. `./setup.sh` turns them into three git repositories
under `cc-ghostty/` (ignored, but for its README and its `.claude/CLAUDE.md`), each with a short history and a `demo-start` tag. Run it
again between takes to start over. It also allows the demo's sessions to run
cc-ghostty without a permission prompt.

`video/record.py` records a take by script, in a GNOME Shell of its own (see
`video/README.md`). By hand, rehearse once before recording: Claude Code asks to trust
each new folder the first time, and remembers it for the next takes.

## Planted bug

`api/brewly_api/orders.py` ignores quantities in the total: two espressos cost 2.50 €
instead of 5.00 €. The symptom shows in `web` (the order confirmation), the fix belongs
in `api`: a natural trigger for the hand-over.

## Suggested script (~1 min 30)

1. **Open everything with one prompt**: from a Claude session in `cc-ghostty/`, named so after its folder:
   > Open each project in its own tab, with its dev server in a pane on the right.

   Claude reads each README for its dev server, then opens one `open-tabs` plan: tab
   `api` and its pane `▶ api-server` (:8000), then `web` (:5173), then `design`'s
   preview (:6006), each tab complete before the next; the focus then comes back to
   the first tab, on Claude's summary.
2. **List and jump**: `/ghostty:sessions` (name, account and repository of each session),
   then `/ghostty:sessions focus api`.
3. **Hand over to an open tab**: in `web`:
   > When I order 2 espressos, the confirmation says 2.50 € instead of 5.00 €. Fix it.

   Claude finds the cause in `api`, cc-ghostty asks where the work should run, **Send
   to an open tab**: the `api` tab comes to the front with the task.
4. **Hand over to a new tab**: after `/ghostty:sessions close design`, in `web`:
   > Add a matcha `btn-accent` variant to the design system and use it for the Order
   > button.

   **Open a new tab**: a new `design` session starts on the task.
5. **Crash and restore**: `pkill ghostty`, start Ghostty again, then
   `/ghostty:restore`: every session comes back in its window, in its place, on its
   conversation.
