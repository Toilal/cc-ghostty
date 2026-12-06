"""The site's pages of the documents, as .github/scripts/site_docs.py renders them."""

from __future__ import annotations

import importlib.util
import posixpath
import sys
from html.parser import HTMLParser
from pathlib import Path
from types import ModuleType
from urllib.parse import unquote, urlsplit

import pytest

ROOT = Path(__file__).parent.parent
BLOB = "https://github.com/Toilal/cc-ghostty/blob/main/"
TREE = "https://github.com/Toilal/cc-ghostty/tree/main/"

TEMPLATE = """<!DOCTYPE html>
<title>{{title}} · cc-ghostty</title>
<meta name="description" content="{{description}}">
<link rel="canonical" href="{{canonical}}">
<link rel="stylesheet" href="{{root}}style.css">
<nav>
{{#pages}}
<a href="{{href}}"{{#current}} aria-current="page"{{/current}}>{{label}}</a>
{{/pages}}
</nav>
{{#has_toc}}
<ol class="toc">
{{#toc}}
<li class="level-{{level}}"><a href="#{{anchor}}">{{text}}</a></li>
{{/toc}}
</ol>
{{/has_toc}}
<main>
{{{content}}}
</main>
<p><a href="{{source_url}}">{{source}}</a>{{#release}} as of {{release}}{{/release}}</p>
"""


def _load() -> ModuleType:
    path = ROOT / ".github" / "scripts" / "site_docs.py"
    spec = importlib.util.spec_from_file_location("site_docs", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


site_docs = _load()


class _Elements(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))


def _elements(page: str) -> list[tuple[str, dict[str, str | None]]]:
    parser = _Elements()
    parser.feed(page)
    parser.close()
    return parser.tags


def _checkout(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    source = tmp_path / "checkout"
    for name, text in files.items():
        file = source / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    template = tmp_path / "template.html"
    template.write_text(TEMPLATE, encoding="utf-8")
    return source, template


def _arguments(source: Path, template: Path, output: Path) -> list[str]:
    return [f"--source={source}", f"--template={template}", f"--output={output}"]


def _documents(*sources: str) -> list[object]:
    return [
        site_docs.Document(
            source,
            f"docs/{Path(source).stem.lower()}.html",
            Path(source).stem,
            f"About {source}.",
        )
        for source in sources
    ]


def _render(tmp_path: Path, files: dict[str, str]) -> dict[str, str]:
    """The pages of a checkout whose markdown files are all documents."""
    source, template = _checkout(tmp_path, files)
    output = tmp_path / "site"
    documents = _documents(*(name for name in files if name.endswith(".md")))
    site_docs.build(source, template, output, documents=documents)
    return {
        file.relative_to(output).as_posix(): file.read_text(encoding="utf-8")
        for file in output.rglob("*.html")
    }


def _page(tmp_path: Path, markdown: str) -> str:
    return _render(tmp_path, {"docs/page.md": f"# Page\n\n{markdown}"})[
        "docs/page.html"
    ]


def test_a_table_is_rendered_in_a_region_the_keyboard_can_scroll(
    tmp_path: Path,
) -> None:
    page = _page(tmp_path, "| Option | Effect |\n| --- | --- |\n| `band` | *where* |\n")

    assert (
        '<div class="table-scroll" role="region" aria-label="Table" tabindex="0">'
        in (page)
    )
    assert "<th>Option</th>" in page
    assert "<td><code>band</code></td>" in page
    assert "<td><em>where</em></td>" in page
    assert "</table>\n</div>" in page


def test_fenced_code_keeps_its_language_and_shows_its_markup_as_text(
    tmp_path: Path,
) -> None:
    page = _page(tmp_path, '```json\n{"dir": "<here>", "a": 1 & 2}\n```\n')

    assert '<pre tabindex="0"><code class="language-json">' in page
    assert '{"dir": "&lt;here&gt;", "a": 1 &amp; 2}' in page


def test_a_shell_comment_is_marked_and_a_hash_inside_a_command_is_not(
    tmp_path: Path,
) -> None:
    page = _page(
        tmp_path,
        "```sh\n"
        "cc-ghostty ps   # running sessions\n"
        "# a line of its own\n"
        'cc-ghostty split down --run "echo # not one" --name a#b\n'
        "```\n",
    )

    assert 'cc-ghostty ps   <span class="c"># running sessions</span>' in page
    assert '<span class="c"># a line of its own</span>' in page
    assert 'cc-ghostty split down --run "echo # not one" --name a#b\n' in page


def test_lists_quotes_emphasis_and_entities_render(tmp_path: Path) -> None:
    page = _page(
        tmp_path,
        "- **A dot** per session\n  - nested `code`\n\n"
        "1. first\n2. second\n\n"
        "> [ghostty] **web** &nbsp; *waits*\n\n"
        "~~gone~~\n",
    )

    assert "<li><strong>A dot</strong> per session\n<ul>" in page
    assert "<li>nested <code>code</code></li>" in page
    assert "<ol>\n<li>first</li>" in page
    assert (
        "<blockquote>\n<p>[ghostty] <strong>web</strong> \xa0 <em>waits</em></p>"
        in (page)
    )
    assert "<s>gone</s>" in page


def test_a_bare_url_becomes_a_link_and_a_file_name_does_not(tmp_path: Path) -> None:
    page = _page(tmp_path, "Open https://example.com/issues with band.md and a.sh.")

    assert '<a href="https://example.com/issues">https://example.com/issues</a>' in page
    assert "with band.md and a.sh." in page


def test_allowed_inline_html_is_kept_with_its_safe_attributes_only(
    tmp_path: Path,
) -> None:
    source, template = _checkout(
        tmp_path,
        {
            "docs/page.md": "# Page\n\n"
            '<img src="media/band.svg" alt="The band" width="760" onerror="x()">\n\n'
            'Press <kbd class="key" onclick="x()">Ctrl</kbd>.\n\n<!-- a note -->\n',
            "docs/media/band.svg": "<svg xmlns='http://www.w3.org/2000/svg'/>",
        },
    )

    site_docs.build(
        source, template, tmp_path / "site", documents=_documents("docs/page.md")
    )

    page = (tmp_path / "site/docs/page.html").read_text(encoding="utf-8")
    assert '<img src="media/band.svg" alt="The band" width="760">' in page
    assert "Press <kbd>Ctrl</kbd>." in page
    assert "a note" not in page
    assert (tmp_path / "site/docs/media/band.svg").is_file()


@pytest.mark.parametrize(
    "markdown",
    [
        "<script>alert(1)</script>",
        "Inline <script>alert(1)</script> script.",
        '<script src="https://example.com/x.js"></script>',
        "<iframe src='https://example.com'></iframe>",
        "<style>body { display: none }</style>",
        '<div onclick="alert(1)">click</div>',
        '<img src="media/band.svg" onload="alert(1)">',
        '<a href="https://example.com" onmouseover="alert(1)">x</a>',
        "[x](javascript:alert(1))",
        "<svg><script>alert(1)</script></svg>",
    ],
)
def test_raw_html_in_a_document_runs_nothing_on_its_page(
    tmp_path: Path, markdown: str
) -> None:
    source, template = _checkout(
        tmp_path,
        {
            "docs/page.md": f"# Page\n\n{markdown}\n",
            "docs/media/band.svg": "<svg xmlns='http://www.w3.org/2000/svg'/>",
        },
    )

    site_docs.build(
        source, template, tmp_path / "site", documents=_documents("docs/page.md")
    )

    page = (tmp_path / "site/docs/page.html").read_text(encoding="utf-8")
    for tag, attributes in _elements(page):
        assert tag not in ("script", "iframe", "style", "svg")
        assert not [name for name in attributes if name.startswith("on")]
        assert not (attributes.get("href") or "").startswith("javascript:")


def test_a_script_url_in_raw_html_fails_the_build(tmp_path: Path) -> None:
    source, template = _checkout(
        tmp_path, {"docs/page.md": '# Page\n\n<a href="javascript:alert(1)">x</a>\n'}
    )

    with pytest.raises(site_docs.SiteDocsError, match=r"javascript:alert\(1\)"):
        site_docs.build(
            source, template, tmp_path / "site", documents=_documents("docs/page.md")
        )


# Each anchor as github.com generates it for that heading: the first five in this
# repository's files at v0.8.0, the last three in nodejs/node's doc/api.
@pytest.mark.parametrize(
    ("heading", "anchor"),
    [
        ("Keys that may not reach Claude Code", "keys-that-may-not-reach-claude-code"),
        ("v0.8.0 (2026-12-05)", "v080-2026-12-05"),
        ("What it runs, reads and stores", "what-it-runs-reads-and-stores"),
        (
            "🔁 Pick up where you left off: after a crash, the next morning, on Monday",
            "-pick-up-where-you-left-off-after-a-crash-the-next-morning-on-monday",
        ),
        ("⏭️ Walk your sessions", "️-walk-your-sessions"),
        ("Class: `StringDecoder`", "class-stringdecoder"),
        ("`new StringDecoder([encoding])`", "new-stringdecoderencoding"),
        ("`stringDecoder.end([buffer])`", "stringdecoderendbuffer"),
    ],
)
def test_a_heading_gets_the_anchor_github_gives_it(heading: str, anchor: str) -> None:
    tokens = site_docs.markdown().parse(f"## {heading}\n")

    assert [h.anchor for h in site_docs.headings_of(tokens)] == [anchor]


def test_repeated_titles_are_numbered_as_github_numbers_them() -> None:
    changelog = (
        "# CHANGELOG\n\n## v0.8.0 (2026-12-05)\n\n### Bug Fixes\n\n### Features\n\n"
        "## v0.7.0 (2026-12-04)\n\n### Bug Fixes\n\n### Features\n\n"
        "## v0.5.2 (2026-12-04)\n\n### Bug Fixes\n"
    )

    headings = site_docs.headings_of(site_docs.markdown().parse(changelog))

    assert [h.anchor for h in headings] == [
        "changelog",
        "v080-2026-12-05",
        "bug-fixes",
        "features",
        "v070-2026-12-04",
        "bug-fixes-1",
        "features-1",
        "v052-2026-12-04",
        "bug-fixes-2",
    ]


def test_every_heading_below_the_title_carries_its_anchor_and_a_link_to_it(
    tmp_path: Path,
) -> None:
    page = _page(tmp_path, "## Plugin `options`\n\ntext\n")

    assert '<h1 id="page">Page</h1>' in page
    assert (
        '<h2 id="plugin-options">Plugin <code>options</code> <a class="anchor" '
        'href="#plugin-options" aria-label="Link to this section: Plugin options">'
        "#</a></h2>"
    ) in page


def test_a_link_between_documents_becomes_a_link_between_pages(tmp_path: Path) -> None:
    pages = _render(
        tmp_path,
        {
            "docs/band.md": "# Band\n\n## Keys\n\n[the log](../CHANGELOG.md), "
            "[here](#keys)\n",
            "docs/cli.md": "# CLI\n\n[keys](band.md#keys), [the band](./band.md)\n",
            "CHANGELOG.md": "# CHANGELOG\n\n[cli](docs/cli.md), "
            "[keys](/docs/band.md#keys)\n",
        },
    )

    assert '<a href="changelog.html">the log</a>' in pages["docs/band.html"]
    assert '<a href="#keys">here</a>' in pages["docs/band.html"]
    assert '<a href="band.html#keys">keys</a>' in pages["docs/cli.html"]
    assert '<a href="band.html">the band</a>' in pages["docs/cli.html"]
    assert '<a href="cli.html">cli</a>' in pages["docs/changelog.html"]
    assert '<a href="band.html#keys">keys</a>' in pages["docs/changelog.html"]


def test_a_link_to_another_file_of_the_repository_goes_to_github_on_main(
    tmp_path: Path,
) -> None:
    page = _render(
        tmp_path,
        {
            "docs/page.md": "# Page\n\n[dev](development.txt), "
            "[code](<../src/a b.py>), [tests](../tests), "
            "[rules](../.claude/CLAUDE.txt#layout)\n",
            "docs/development.txt": "",
            "src/a b.py": "",
            "tests/test_a.py": "",
            ".claude/CLAUDE.txt": "",
        },
    )["docs/page.html"]

    assert f'<a href="{BLOB}docs/development.txt">dev</a>' in page
    assert f'<a href="{BLOB}src/a%20b.py">code</a>' in page
    assert f'<a href="{TREE}tests">tests</a>' in page
    assert f'<a href="{BLOB}.claude/CLAUDE.txt#layout">rules</a>' in page


def test_an_external_link_stays_as_written(tmp_path: Path) -> None:
    page = _page(
        tmp_path,
        "[PyPI](https://pypi.org/project/cc-ghostty/#files), "
        "[mail](mailto:a@example.com)",
    )

    assert '<a href="https://pypi.org/project/cc-ghostty/#files">PyPI</a>' in page
    assert '<a href="mailto:a@example.com">mail</a>' in page


def _six(tmp_path: Path, files: dict[str, str]) -> tuple[Path, Path]:
    """A checkout holding every document of the list, each a title and a section."""
    documents = {d.source: "# Title\n\n## Keys\n" for d in site_docs.DOCUMENTS}
    return _checkout(tmp_path, {**documents, **files})


@pytest.mark.parametrize(
    ("link", "message"),
    [
        ("band.md#no-such-heading", "no such anchor in docs/band.md"),
        ("#nowhere", "no such anchor in docs/cli.md"),
        ("missing.md", "no docs/missing.md in the repository"),
        ("../../elsewhere.md", "outside the repository"),
        ("../src/gone.py", "no src/gone.py in the repository"),
        ("../README.md#not-there", "no such anchor in README.md"),
        ("ftp://example.com/file", "not an http, https or mailto link"),
    ],
)
def test_a_link_that_leads_nowhere_fails_the_build_and_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], link: str, message: str
) -> None:
    source, template = _six(
        tmp_path,
        {
            "docs/cli.md": f"# CLI\n\ntext\n\n[a link]({link})\n",
            "README.md": "# Read me\n\n## Install\n",
        },
    )
    output = tmp_path / "site"

    status = site_docs.main(_arguments(source, template, output))

    assert status == 1
    assert f"site-docs: docs/cli.md:5: {link}: {message}" in capsys.readouterr().err
    assert not output.exists()


def test_every_broken_link_is_named_not_only_the_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, template = _six(
        tmp_path,
        {
            "docs/cli.md": "# CLI\n\n[one](gone.md)\n",
            "CHANGELOG.md": "# CHANGELOG\n\n[two](docs/band.md#gone)\n",
        },
    )

    status = site_docs.main(_arguments(source, template, tmp_path / "site"))

    errors = capsys.readouterr().err
    assert status == 1
    assert "site-docs: docs/cli.md:3: gone.md: no docs/gone.md in the repository" in (
        errors
    )
    assert "site-docs: CHANGELOG.md:3: docs/band.md#gone: no such anchor" in errors


def test_a_link_to_a_heading_of_another_markdown_file_keeps_its_anchor(
    tmp_path: Path,
) -> None:
    source, template = _checkout(
        tmp_path,
        {
            "docs/page.md": "# Page\n\n[install](../README.md#install)\n",
            "README.md": "# Read me\n\n## Install\n",
        },
    )

    site_docs.build(
        source, template, tmp_path / "site", documents=_documents("docs/page.md")
    )

    page = (tmp_path / "site/docs/page.html").read_text(encoding="utf-8")
    assert f'<a href="{BLOB}README.md#install">install</a>' in page


def test_a_page_carries_its_title_description_canonical_url_and_navigation(
    tmp_path: Path,
) -> None:
    source, template = _checkout(
        tmp_path, {"docs/band.md": "# The *band*\n", "CHANGELOG.md": "# CHANGELOG\n"}
    )

    site_docs.build(
        source,
        template,
        tmp_path / "site",
        release="v1.2.3",
        documents=_documents("docs/band.md", "CHANGELOG.md"),
    )

    page = (tmp_path / "site/docs/band.html").read_text(encoding="utf-8")
    assert "<title>The band · cc-ghostty</title>" in page
    assert '<meta name="description" content="About docs/band.md.">' in page
    assert (
        '<link rel="canonical" href="https://toilal.github.io/cc-ghostty/docs/band.html">'
        in page
    )
    assert '<link rel="stylesheet" href="../style.css">' in page
    assert '<a href="band.html" aria-current="page">band</a>' in page
    assert '<a href="changelog.html">CHANGELOG</a>' in page
    assert f'<a href="{BLOB}docs/band.md">docs/band.md</a> as of v1.2.3' in page


def test_a_long_document_gets_a_table_of_contents_and_a_short_one_none(
    tmp_path: Path,
) -> None:
    pages = _render(
        tmp_path,
        {
            "docs/long.md": "# Long\n\n## One\n\n### Inside `one`\n\n## Two\n",
            "docs/short.md": "# Short\n\n## One\n\n## Two\n",
        },
    )

    assert (
        '<li class="level-2"><a href="#one">One</a></li>\n'
        '<li class="level-3"><a href="#inside-one">Inside one</a></li>\n'
        '<li class="level-2"><a href="#two">Two</a></li>'
    ) in pages["docs/long.html"]
    assert 'class="toc"' not in pages["docs/short.html"]


def test_a_changelog_lists_its_releases_without_their_repeated_sections(
    tmp_path: Path,
) -> None:
    releases = "".join(
        f"## v0.{n}.0\n\n### Bug Fixes\n\n### Features\n\n" for n in (3, 2, 1)
    )

    page = _render(tmp_path, {"CHANGELOG.md": f"# CHANGELOG\n\n{releases}"})[
        "docs/changelog.html"
    ]

    toc = page.split('<ol class="toc">')[1].split("</ol>")[0]
    assert toc.count("<li") == 3
    assert '<li class="level-2"><a href="#v030">v0.3.0</a></li>' in toc


def test_a_name_the_script_does_not_know_in_the_template_fails_the_build(
    tmp_path: Path,
) -> None:
    source, template = _checkout(tmp_path, {"docs/page.md": "# Page\n"})
    template.write_text("<main>{{{content}}}</main>{{edited}}", encoding="utf-8")

    with pytest.raises(site_docs.SiteDocsError, match="asks for edited"):
        site_docs.build(
            source, template, tmp_path / "site", documents=_documents("docs/page.md")
        )


def test_a_document_missing_from_the_checkout_fails_the_build(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first, missing = site_docs.DOCUMENTS[:2]
    source, template = _checkout(tmp_path, {first.source: "# First\n"})

    status = site_docs.main(_arguments(source, template, tmp_path / "site"))

    assert status == 1
    assert f"site-docs: {missing.source}: no such document" in capsys.readouterr().err


@pytest.fixture(scope="module")
def real_pages(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """The pages of this checkout's documents."""
    work = tmp_path_factory.mktemp("site-docs")
    template = work / "template.html"
    template.write_text(TEMPLATE, encoding="utf-8")
    output = work / "site"
    written = site_docs.build(ROOT, template, output, release="v0.0.0")
    assert all(file.is_file() for file in written)
    return {
        file.relative_to(output).as_posix(): file.read_text(encoding="utf-8")
        for file in output.rglob("*.html")
    }


def test_every_document_of_the_list_has_its_page(real_pages: dict[str, str]) -> None:
    assert sorted(real_pages) == [
        "docs/band.html",
        "docs/changelog.html",
        "docs/cli.html",
        "docs/configuration.html",
        "docs/how-it-works.html",
        "docs/privacy.html",
        "docs/troubleshooting.html",
    ]
    assert sorted(real_pages) == sorted(d.page for d in site_docs.DOCUMENTS)
    for document in site_docs.DOCUMENTS:
        assert len(document.description) <= 160, document.source


def test_every_link_and_anchor_of_the_real_pages_resolves(
    real_pages: dict[str, str],
) -> None:
    anchors = {
        path: {attrs["id"] for _, attrs in _elements(page) if attrs.get("id")}
        for path, page in real_pages.items()
    }
    broken = []
    checked = 0
    for path, page in real_pages.items():
        for tag, attributes in _elements(page):
            target = attributes.get("href") if tag == "a" else attributes.get("src")
            if tag not in ("a", "img") or target is None:
                continue
            checked += 1
            parts = urlsplit(target)
            if target.startswith((BLOB, TREE)):
                file = ROOT / unquote(parts.path.split("/main/", 1)[1])
                if not file.exists():
                    broken.append(f"{path}: {target}")
            elif not parts.scheme:
                there = path
                if parts.path:
                    there = posixpath.normpath(
                        posixpath.join(posixpath.dirname(path), parts.path)
                    )
                if tag == "img":
                    if not (ROOT / there).is_file():
                        broken.append(f"{path}: {target}")
                elif there not in real_pages or (
                    parts.fragment and unquote(parts.fragment) not in anchors[there]
                ):
                    broken.append(f"{path}: {target}")

    assert checked > 100
    assert broken == []


def test_the_real_documents_link_to_each_other_as_pages(
    real_pages: dict[str, str],
) -> None:
    assert (
        '<a href="band.html#taken-to-them-once-you-are-idle">details</a>'
        in real_pages["docs/configuration.html"]
    )
    assert ".md" not in "".join(
        attributes.get("href") or ""
        for page in real_pages.values()
        for tag, attributes in _elements(page)
        if tag == "a" and not urlsplit(attributes.get("href") or "").scheme
    )


def test_the_real_pages_hold_no_script_and_no_event_handler(
    real_pages: dict[str, str],
) -> None:
    for path, page in real_pages.items():
        for tag, attributes in _elements(page):
            assert tag not in ("script", "iframe", "object", "embed", "style"), path
            assert not [name for name in attributes if name.startswith("on")], path
            for name in ("href", "src"):
                scheme = urlsplit(attributes.get(name) or "").scheme
                assert scheme in ("", "http", "https", "mailto"), path


def test_rendering_twice_gives_the_same_pages(
    real_pages: dict[str, str], tmp_path: Path
) -> None:
    template = tmp_path / "template.html"
    template.write_text(TEMPLATE, encoding="utf-8")

    site_docs.build(ROOT, template, tmp_path / "site", release="v0.0.0")

    for path, page in real_pages.items():
        assert (tmp_path / "site" / path).read_text(encoding="utf-8") == page
