# cc-ghostty demo: Brewly

The `demo` branch of [cc-ghostty](https://github.com/Toilal/cc-ghostty): the demo, the
tooling that records and edits the README video, and the one that draws the plugin's
icon, kept out of the plugin. It runs the plugin of the repository's main checkout
(`develop`), or of the checkout `CC_GHOSTTY_PLUGIN` names. Work on it in the worktree
`.claude/worktrees/demo`.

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

## The video's script (~1 min)

What `video/record.py` plays, five scenes in the main session's window:

1. **One prompt, every tab**: from a Claude session in `cc-ghostty/`, named so after
   its folder:
   > Open each project in its own tab, with its dev server in a pane on the right.

   Claude reads each README for its dev server, then opens one `open-tabs` plan: tab
   `api` and its pane `▶ api-server` (:8000), then `web` (:5173), then `design`'s
   preview (:6006), each tab complete before the next; the focus then comes back to
   the first tab, on Claude's summary. The band shows under the prompt.
2. **One repository, one session**: still in `cc-ghostty`:
   > In api, add GET /orders, paginated with limit and offset, with tests.

   cc-ghostty asks where the work should run: **Send to an open tab**. `api`'s tab
   comes to the front and its session sets to work; it reports back to `cc-ghostty`
   as it goes. **Ctrl+→** walks to `web`:
   > Make the checkout responsive: the cart goes under the menu on a phone.

   **Ctrl+→** to `design`:
   > Add a matcha accent color token, a btn-accent variant using it and a preview of
   > every button variant, then ask me which matcha shade I prefer.

   **Ctrl+→** back to `cc-ghostty`: three sessions at work.
3. **Keep an eye on your agents**: **Ctrl+↓** goes from one session at work to the
   next, then back to `cc-ghostty`.
4. **Answer what waits**: `design` asks which shade: its dot turns orange, its tab
   rings, the band shows `? design`. **Ctrl+↑** takes you there; pick the recommended
   shade and you are back in `cc-ghostty`.
5. **Know who's done**: the sessions finish one after the other, their dots green,
   their tabs ringing; `api`'s report shows in `cc-ghostty`.

By hand, two more things to show: the planted bug handed over from `web`
(> When I order 2 espressos, the confirmation says 2.50 € instead of 5.00 €. Fix it.),
and a crash: `pkill ghostty`, start Ghostty again, then `/ghostty:restore`: every
session comes back in its window, in its place, on its conversation.
