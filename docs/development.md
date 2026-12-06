# Development

```sh
uv sync
uv run pre-commit install
uv run pytest
```

Pre-commit runs ruff (lint and format), mypy (strict, for Linux and macOS), vermin
(nothing newer than Python 3.9, which mypy cannot check for) and commitizen
(Conventional Commits). The plugin is the `plugin/` folder, and only it ships: the
tests, the docs and the tooling stay outside. `claude plugin validate --strict
--profile directory plugin` checks its manifest, hooks and mod the way Claude Code and
the plugin directory read them. `claude plugin test` runs only the tests under the
plugin's folder, so `tests/mod/run` copies `plugin/` with `tests/mod` and
`tests/fixtures` beside it into a temporary folder, type-checks the mod and its tests
there (`claude plugin validate --strict`) and runs them. The CI's `mod` job runs these,
and validates the marketplace, on the latest Claude Code (on every push and every
night, printing its version), failing on any warning; a release waits for it. See [`.claude/CLAUDE.md`](../.claude/CLAUDE.md) for the code layout and its
constraints.

## Integration tests

`tests/integration/` drives a real Ghostty: it opens tabs, restores sessions, focuses
and closes them, splits panes (macOS), goes to a session that waits under the
watcher's eye, and checks the result on screen. Claude is
played by `fake_claude.py`, which registers like Claude Code and paints its terminal
in a color the test picks: screenshots then show which session is where. Each test
gets a Ghostty of its own, with its own home and state directory: they pass alone
and in any order (the Linux job runs them a second time, last to first:
`CC_GHOSTTY_IT_REVERSE=1`).

They run in CI against the latest Ghostty release (workflow `integration`, on every
push, pull request and nightly):

- **Linux**: the latest release built from its source tarball for a baseline CPU
  (cached per version; the snap cannot run on GitHub's runners and the AppImage's
  own Mesa cannot draw on Xvfb), drawn by Xvfb with Mesa's software OpenGL; AT-SPI
  reads the windows' tabs.
- **macOS**: the `ghostty` Homebrew cask, driven through AppleScript; the job writes
  Apple Events grants to the runner's TCC databases, since nobody can answer macOS's
  Automation prompt there.

Screenshots and Ghostty's log are uploaded as artifacts of each run. Locally (Linux),
with Ghostty, Xvfb and `at-spi2-core` installed:

```sh
CC_GHOSTTY_INTEGRATION=1 XDG_RUNTIME_DIR="$(mktemp -d)" dbus-run-session -- uv run pytest tests/integration
```

`dbus-run-session` gives the tests a private session bus, so they never reach the
Ghostty of your desktop (the fixture refuses to run if a Ghostty already owns the bus).
The runtime directory of their own keeps the accessibility bus that bus starts for
Ghostty away from your desktop's: in your runtime directory, its socket can take the
place of your desktop's (both are named after the `DISPLAY` they start with) and be
removed with it, leaving every application started since unable to read the
accessibility tree until you log in again (the fixture refuses a runtime directory
that holds a session bus).
On macOS they only run in CI: they drive the machine's Ghostty.

## Running your working copy as the plugin

Link the clone's `plugin/` folder into the `skills/` folder of your Claude config dir
(`~/.claude`, or `$CLAUDE_CONFIG_DIR` if you set it):

```sh
ln -s "$PWD/plugin" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/cc-ghostty"
claude plugin list    # shows ghostty@skills-dir, Status: ✔ loaded
```

Claude Code loads a plugin found there straight from the folder, with no copy into its
plugin cache, as `ghostty@skills-dir`, hooks and mod included:

- Python changes apply at the next call: hooks and the mod run `scripts/cc-ghostty` from
  the clone;
- the mod (`hooks/register.ts` and the modules it imports) reloads when you save it;
- `hooks/hooks.json`, `skills/` and `plugin.json` changes apply to new sessions (or
  after `/reload-plugins`).

Uninstall a `/plugin install`ed copy first so the two don't both run. To remove the
dev install, delete the link: `rm "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/cc-ghostty"`.

## Branches and releases

`develop` is the default branch: work lands there, and contributions target it. `main`
only receives releases, through a pull request from `develop` opened and merged by the
maintainer:

```sh
gh pr create --base main --head develop --title "release" --body ""
gh pr merge --merge    # merge commit only: main and develop keep the same history
```

`main` is protected by a ruleset: pull request required (merge commit only), no force
push or deletion, and one check to require, `gate`. It fails unless `main-guard` (the
pull request comes from the owner, from this repository's `develop`), `lint`,
`commitizen`, `mod`, `build` and every test cell succeeded. GitHub counts a job its
`if` skipped as successful, a required one too, and reads a required check from the
latest run of the workflow on the commit: the release pull request therefore runs
every job again, where a pull request from another branch of this repository leaves
them to the branch's pushes (`gate` passes there, and says nothing). The ruleset's
only bypass is the release deploy key.

On a branch, `commitizen` checks every commit since the branch left `develop`, at
each push.

The merge pushes `main`, which runs the CI, then five jobs, with
[python-semantic-release](https://python-semantic-release.readthedocs.io) (locked in
`uv.lock`, group `release`):

1. `release` computes the next version from the Conventional Commits since the last
   tag (`fix` → patch, `feat` → minor, `!` or `BREAKING CHANGE` → major; still `0.x`
   for now), and stops there when nothing is releasable; it writes it to
   `pyproject.toml`, `plugin/src/cc_ghostty/__init__.py` and `plugin/.claude-plugin/plugin.json`,
   updates `CHANGELOG.md` and `uv.lock`, commits `chore(release): release vX.Y.Z` and
   tags `vX.Y.Z`, then pushes commit and tag in one atomic push over SSH with the
   `RELEASE_DEPLOY_KEY` deploy key (secret of the `pypi` environment, limited to
   `main`);
2. `package` builds the package from the tag, in a job that holds no secret and no
   right but to read the repository (the build fetches its backend unpinned);
3. `publish` uploads the files `package` built to
   [PyPI](https://pypi.org/project/cc-ghostty/) (Trusted Publishing, skipping the files
   PyPI already has), and creates the GitHub release with its notes and files;
4. `merge-back` merges `main` back into `develop`, whether `publish` succeeded or not.
5. `site`, once `publish` is done, renders the tag's documents into
   [the site's pages](#the-sites-pages-of-the-documents) and pushes them to `gh-pages`.

`publish` and `site` can run again for the same tag. When one fails, "Re-run failed
jobs" on the run, or run the `ci` workflow by hand on `main` with the tag
(`gh workflow run ci --ref main -f tag=vX.Y.Z`), which runs `package`, `publish`,
then `site`. Nothing waits for `site`: when it fails, the release is out and the site
keeps the pages of the release before.

The marketplace (`.claude-plugin/marketplace.json`, read from `develop`, the default
branch) installs the plugin's folder from `main` (a `git-subdir` source): users get
releases, never `develop`, and only `plugin/`. The
plugin's version matters to Claude Code too: it caches an installed plugin by the
`version` of `plugin.json`, so users only get a change once a release bumps it. They
then update with `/plugin marketplace update cc-ghostty` and
`/plugin update ghostty@cc-ghostty` (or turn on the marketplace's auto-update).

What each page describes:

- `README.md` describes its own branch: it becomes that release's PyPI page. It links
  the repository's files on `main` (`blob/main/…`), so a page new on `develop` is a
  dead link on GitHub's home until released; images may stay on `develop`.
- The site (branch `gh-pages`) describes the latest release and links to `main` only:
  a feature's site commit is pushed once the feature is released. Its pages of the
  documents follow by themselves, at each release.

## The site's pages of the documents

The site holds a page for each of `docs/band.md`, `docs/cli.md`,
`docs/configuration.md`, `docs/troubleshooting.md`, `docs/how-it-works.md` and
`CHANGELOG.md`: `docs/band.html` … `docs/changelog.html` on `gh-pages`. The markdown
of this branch is their only source; the pages are never edited by hand.

`.github/scripts/site_docs.py` renders them with
[markdown-it-py](https://markdown-it-py.readthedocs.io) (locked in `uv.lock`, group
`site`; the plugin itself still needs nothing but Python). It fills the page template
found on `gh-pages` (`docs.template.html`, styled by `docs.css`): the look lives
there, not in the script. Along the way it:

- gives each heading the anchor GitHub gives it, and long documents a table of
  contents;
- turns a link between two documents into a link between their pages, a link to
  another file of the repository into a link to that file on `main`, and copies the
  images the documents show (from `docs/`);
- keeps raw HTML from a short list of tags (`kbd`, `img`, `details`…) with their safe
  attributes, and shows any other as text: a page runs no script;
- fails, naming it, on a link whose document, anchor or file does not exist.
  `tests/test_site_docs.py` renders this checkout's documents, so such a link fails
  the tests before it fails a release.

The `site` job runs it at each release, on the released tag: a document changed on
`develop` changes nothing on the site until then. To add a document, add it to
`DOCUMENTS` in the script; the path of a page is public (`llms.txt`, `sitemap.xml`
and the site's home page name it), so keep it. `DOCUMENTS` lists them by priority:
the documents' row on the site follows its order.

To see the pages before a release, render them into a worktree of `gh-pages` and
serve it:

```sh
git worktree add .claude/worktrees/gh-pages gh-pages    # once
uv run python .github/scripts/site_docs.py \
  --template .claude/worktrees/gh-pages/docs.template.html \
  --output .claude/worktrees/gh-pages
python3 -m http.server --directory .claude/worktrees/gh-pages   # then /docs/band.html
git -C .claude/worktrees/gh-pages restore docs    # the release writes them, not you
```
