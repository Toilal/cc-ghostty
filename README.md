# cc-ghostty's site

The static page served at https://toilal.github.io/cc-ghostty/ by GitHub Pages, from
this branch as is: no build step, no framework. The plugin's code lives on `develop`. The page describes the latest release
and links to `main` only: a feature's site commit is pushed once the feature is released.

- `index.html`, `style.css`, `main.js`: the page.
- `toc.js`: the "On this page" list of the page and of the documents' pages, which
  marks the section being read.
- `docs/`: a page per document of the repository (`docs/band.md`, `docs/cli.md`,
  `docs/configuration.md`, `docs/troubleshooting.md`, `docs/how-it-works.md` and
  `CHANGELOG.md`), with the images they show. **Generated, never edited by hand**:
  at each release, the `site` job of the `ci` workflow removes the folder, renders
  the released tag's markdown with that tag's `.github/scripts/site_docs.py` and
  pushes the result here. To change a page's text, change the markdown on `develop`.
  The pages' paths are public (`llms.txt`, `sitemap.xml`, the home page): keep them.
- `docs.template.html`, `docs.css`: the look of those pages. The script fills the
  template's tags, read as Mustache reads them: `{{title}}`, `{{description}}`,
  `{{canonical}}`, `{{root}}` (the way up to this folder), `{{{content}}}`,
  `{{#has_toc}}` and `{{#toc}}` (`level`, `anchor`, `text`), `{{#pages}}` (`href`,
  `label`, `current`), `{{source}}`, `{{source_url}}` and `{{release}}`; a tag it
  does not know fails the release's `site` job. In the content, `docs.css` styles
  what the script marks: `a.anchor` in the headings, `div.table-scroll` around
  tables, `span.c` on shell comments. A change of look reaches the pages at the
  next release, or at once by rendering them again (`docs/development.md` on
  `develop` tells how) and committing the result with the change.
- `media/`: the demo video (`cc-ghostty-demo.mp4`, its poster, and the GIF the README
  shows), made by `video/build.py` on the `demo` branch; `social.jpg` is the link preview.
- `llms.txt`, `sitemap.xml`: the site for language models and for search engines.
- `fonts/`: Ubuntu (Ubuntu Font Licence 1.0, `fonts/LICENCE-ubuntu.txt`).
