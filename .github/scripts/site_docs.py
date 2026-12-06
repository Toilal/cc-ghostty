"""Render the repository's documents into pages of the site.

The look is the site's: this script fills the page template found on `gh-pages`
(`docs.template.html`, its tags read as Mustache reads them) and writes one page per
document under the site's `docs/`, with the images the documents show.

    uv run --only-group site python .github/scripts/site_docs.py \
        --source . --template ../site/docs.template.html --output ../site

The template gets `title`, `label`, `description`, `canonical`, `root` (the way up
to the site's root), `content` (HTML: in triple braces), `has_toc` and `toc` (each
entry its `level`, `anchor` and `text`), `pages` (each its `href`, `label` and
`current`), `source`, `source_url` and `release`. In the content, the stylesheet
finds `a.anchor` in the headings, `div.table-scroll` around the tables and `span.c`
on the comments of shell lines.
"""

from __future__ import annotations

import argparse
import html
import posixpath
import re
import shutil
import sys
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable
from urllib.parse import quote, unquote, urlsplit

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererProtocol
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

SITE = "https://toilal.github.io/cc-ghostty/"
REPOSITORY = "https://github.com/Toilal/cc-ghostty"
BRANCH = "main"


@dataclass(frozen=True)
class Document:
    source: str
    page: str
    label: str
    description: str


# The pages' paths are public: llms.txt, sitemap.xml and the site's home page name them.
# Their order, by priority, is the documents' row on the site.
DOCUMENTS = (
    Document(
        "docs/band.md",
        "docs/band.html",
        "The band",
        "The band of your Claude Code sessions under the prompt in Ghostty: what it "
        "shows, the keys that walk it, its options and the automatic switches.",
    ),
    Document(
        "docs/configuration.md",
        "docs/configuration.html",
        "Configuration",
        "Every cc-ghostty plugin option and environment variable, and the directory "
        "it keeps its state in.",
    ),
    Document(
        "docs/troubleshooting.md",
        "docs/troubleshooting.html",
        "Troubleshooting",
        "cc-ghostty troubleshooting: symptoms, causes and fixes for the band, tabs "
        "and panes, the automatic switches and restore.",
    ),
    Document(
        "docs/how-it-works.md",
        "docs/how-it-works.html",
        "How it works",
        "How cc-ghostty works: what counts as an interrupted session, naming, the "
        "band and its watcher, the hand-over, driving Ghostty on Linux and macOS.",
    ),
    Document(
        "docs/cli.md",
        "docs/cli.html",
        "Command line reference",
        "Every cc-ghostty command and option: list, focus and close sessions, open "
        "tabs and panes, restore them after a crash, check the setup.",
    ),
    Document(
        "docs/privacy.md",
        "docs/privacy.html",
        "Privacy",
        "cc-ghostty collects no data and makes no network request: what it reads and "
        "stores on your machine, for how long, and how to delete it.",
    ),
    Document(
        "CHANGELOG.md",
        "docs/changelog.html",
        "Changelog",
        "What changed in each release of cc-ghostty.",
    ),
)

# Where a local image may land in the site: beside the pages.
ASSETS = "docs/"

TOC_MIN_ENTRIES = 3

ALLOWED_HTML: Mapping[str, frozenset[str]] = {
    "a": frozenset({"href", "title"}),
    "b": frozenset(),
    "br": frozenset(),
    "code": frozenset(),
    "dd": frozenset(),
    "details": frozenset({"open"}),
    "div": frozenset(),
    "dl": frozenset(),
    "dt": frozenset(),
    "em": frozenset(),
    "i": frozenset(),
    "img": frozenset({"src", "alt", "title", "width", "height"}),
    "kbd": frozenset(),
    "p": frozenset(),
    "s": frozenset(),
    "span": frozenset(),
    "strong": frozenset(),
    "sub": frozenset(),
    "summary": frozenset(),
    "sup": frozenset(),
}
URL_ATTRIBUTES = frozenset({"href", "src"})
SCHEMES = frozenset({"http", "https", "mailto"})
ACTIVE_TAGS = frozenset(
    {"script", "style", "iframe", "object", "embed", "form", "link", "meta", "base"}
)
SHELLS = frozenset({"sh", "bash", "zsh", "shell", "console"})


class SiteDocsError(Exception):
    pass


class BrokenLink(SiteDocsError):
    pass


def slug(text: str) -> str:
    """The anchor GitHub gives a heading, before it numbers the repeated ones."""
    kept = (
        char
        for char in text.lower()
        if char in "- "
        or unicodedata.category(char)[0] in "LM"
        or unicodedata.category(char) in ("Nd", "Pc")
    )
    return "".join(kept).replace(" ", "-")


class Slugger:
    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def anchor(self, text: str) -> str:
        base = anchor = slug(text)
        while anchor in self._seen:
            self._seen[base] += 1
            anchor = f"{base}-{self._seen[base]}"
        self._seen[anchor] = 0
        return anchor


@dataclass(frozen=True)
class Heading:
    level: int
    anchor: str
    text: str


@dataclass
class Page:
    document: Document
    tokens: list[Token]
    headings: list[Heading]
    anchors: frozenset[str] = field(init=False)

    def __post_init__(self) -> None:
        self.anchors = frozenset(heading.anchor for heading in self.headings)

    @property
    def title(self) -> str:
        first = next((h for h in self.headings if h.level == 1), None)
        if first is None:
            raise SiteDocsError(f"{self.document.source}: no level 1 heading")
        return first.text

    def toc(self) -> list[Heading]:
        thirds = [h.text for h in self.headings if h.level == 3]
        levels = (2, 3) if len(set(thirds)) == len(thirds) else (2,)
        entries = [h for h in self.headings if h.level in levels]
        return entries if len(entries) >= TOC_MIN_ENTRIES else []


def _heading_text(inline: Token) -> str:
    parts = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
    return "".join(parts)


def _render_anchor(
    self: RendererProtocol,
    tokens: Sequence[Token],
    idx: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    anchor = html.escape(str(tokens[idx].meta["anchor"]))
    label = html.escape(f"Link to this section: {tokens[idx].meta['text']}")
    return f' <a class="anchor" href="#{anchor}" aria-label="{label}">#</a>'


def _render_table_open(
    self: RendererProtocol,
    tokens: Sequence[Token],
    idx: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    # Focusable, so that the keyboard scrolls a table wider than the page.
    return (
        '<div class="table-scroll" role="region" aria-label="Table" tabindex="0">\n'
        "<table>\n"
    )


def _render_table_close(
    self: RendererProtocol,
    tokens: Sequence[Token],
    idx: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    return "</table>\n</div>\n"


def _shell_line(line: str) -> str:
    """A shell line, its trailing comment in a `c` span."""
    quote_char = ""
    skip = False
    for at, char in enumerate(line):
        if skip:
            skip = False
        elif char == "\\" and quote_char != "'":
            skip = True
        elif quote_char:
            if char == quote_char:
                quote_char = ""
        elif char in "'\"":
            quote_char = char
        elif char == "#" and (at == 0 or line[at - 1].isspace()):
            comment = html.escape(line[at:], quote=False)
            return (
                f'{html.escape(line[:at], quote=False)}<span class="c">{comment}</span>'
            )
    return html.escape(line, quote=False)


def _render_code(
    self: RendererProtocol,
    tokens: Sequence[Token],
    idx: int,
    options: OptionsDict,
    env: EnvType,
) -> str:
    token = tokens[idx]
    words = token.info.split()
    language = words[0] if words else ""
    if language in SHELLS:
        code = "\n".join(_shell_line(line) for line in token.content.split("\n"))
    else:
        code = html.escape(token.content, quote=False)
    attribute = f' class="language-{html.escape(language)}"' if language else ""
    return f'<pre tabindex="0"><code{attribute}>{code}</code></pre>\n'


def markdown() -> MarkdownIt:
    md = MarkdownIt("gfm-like", {"xhtmlOut": False})
    # As GitHub: a URL with its scheme is a link, `band.md` or `plan.json` is not.
    assert md.linkify is not None
    md.linkify.set({"fuzzy_link": False, "fuzzy_email": False, "fuzzy_ip": False})
    md.add_render_rule("heading_anchor", _render_anchor)
    md.add_render_rule("table_open", _render_table_open)
    md.add_render_rule("table_close", _render_table_close)
    md.add_render_rule("fence", _render_code)
    md.add_render_rule("code_block", _render_code)
    return md


def headings_of(tokens: Sequence[Token]) -> list[Heading]:
    """The headings of a document, each `heading_open` given its anchor."""
    slugger = Slugger()
    headings = []
    for at, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[at + 1]
        text = _heading_text(inline)
        anchor = slugger.anchor(text)
        token.attrSet("id", anchor)
        level = int(token.tag[1])
        if level > 1:
            link = Token("heading_anchor", "", 0, meta={"anchor": anchor, "text": text})
            inline.children = [*(inline.children or []), link]
        headings.append(Heading(level, anchor, text))
    return headings


class _Sanitizer(HTMLParser):
    """Raw HTML reduced to the allowed tags and attributes; the rest shows as text."""

    def __init__(self, resolve: Callable[[str, bool], str]) -> None:
        super().__init__(convert_charrefs=False)
        self._resolve = resolve
        self.out: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        allowed = ALLOWED_HTML.get(tag)
        if allowed is None:
            self.out.append(html.escape(self.get_starttag_text() or ""))
            return
        parts = [tag]
        for name, value in attrs:
            if name not in allowed:
                continue
            if value is None:
                parts.append(name)
                continue
            if name in URL_ATTRIBUTES:
                value = self._resolve(value, tag == "img")
            parts.append(f'{name}="{html.escape(value)}"')
        self.out.append(f"<{' '.join(parts)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        closing = f"</{tag}>"
        self.out.append(closing if tag in ALLOWED_HTML else html.escape(closing))

    def handle_data(self, data: str) -> None:
        self.out.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        self.out.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        self.out.append(f"&#{name};")


def sanitize(raw: str, resolve: Callable[[str, bool], str]) -> str:
    sanitizer = _Sanitizer(resolve)
    sanitizer.feed(raw)
    sanitizer.close()
    return "".join(sanitizer.out)


class _ActiveContent(HTMLParser):
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ACTIVE_TAGS:
            raise SiteDocsError(f"a <{tag}> element in the rendered content")
        for name, value in attrs:
            if name.startswith("on"):
                raise SiteDocsError(f"a {name} attribute in the rendered content")
            if name in URL_ATTRIBUTES and urlsplit(value or "").scheme not in (
                SCHEMES | {""}
            ):
                raise SiteDocsError(f"{name}={value!r} in the rendered content")


def refuse_active_content(content: str) -> None:
    """Whatever the source holds, a page runs nothing and loads nothing of its own."""
    checker = _ActiveContent()
    checker.feed(content)
    checker.close()


class Site:
    """The documents of a checkout, their links pointed where they lead from the pages.

    SiteDocsError names every link that leads nowhere.
    """

    def __init__(self, source: Path, documents: Sequence[Document] = DOCUMENTS) -> None:
        self.source = source
        self.md = markdown()
        self.assets: set[str] = set()
        self._anchors: dict[str, frozenset[str]] = {}
        self.pages: dict[str, Page] = {}
        for document in documents:
            tokens = self._parse(document.source)
            page = Page(document, tokens, headings_of(tokens))
            self.pages[document.source] = page
            self._anchors[document.source] = page.anchors
        errors = [
            error for page in self.pages.values() for error in self._rewrite(page)
        ]
        if errors:
            raise SiteDocsError("\n".join(errors))

    def _parse(self, path: str) -> list[Token]:
        file = self.source / path
        if not file.is_file():
            raise SiteDocsError(f"{path}: no such document in {self.source}")
        return self.md.parse(file.read_text(encoding="utf-8"))

    def _anchors_of(self, path: str) -> frozenset[str]:
        if path not in self._anchors:
            headings = headings_of(self._parse(path))
            self._anchors[path] = frozenset(h.anchor for h in headings)
        return self._anchors[path]

    def resolve(self, page: Page, target: str, image: bool = False) -> str:
        """Where a link of a document leads from its page."""
        parts = urlsplit(target)
        if parts.scheme or parts.netloc:
            if parts.scheme not in SCHEMES:
                raise BrokenLink("not an http, https or mailto link")
            return target
        here = page.document
        fragment = unquote(parts.fragment)
        if not parts.path:
            if fragment and fragment not in page.anchors:
                raise BrokenLink(f"no such anchor in {here.source}")
            return target
        path = unquote(parts.path)
        if path.startswith("/"):
            path = posixpath.normpath(path.lstrip("/"))
        else:
            path = posixpath.normpath(
                posixpath.join(posixpath.dirname(here.source), path)
            )
        if path == ".." or path.startswith("../"):
            raise BrokenLink("outside the repository")
        file = self.source / path
        if not file.exists():
            raise BrokenLink(f"no {path} in the repository")
        suffix = f"#{quote(fragment)}" if fragment else ""
        from_page = posixpath.dirname(here.page)
        if path in self.pages:
            if fragment and fragment not in self.pages[path].anchors:
                raise BrokenLink(f"no such anchor in {path}")
            return posixpath.relpath(self.pages[path].document.page, from_page) + suffix
        if image:
            if not path.startswith(ASSETS) or not file.is_file():
                raise BrokenLink(f"an image must be a file under {ASSETS}")
            self.assets.add(path)
            return posixpath.relpath(path, from_page)
        if fragment and path.endswith(".md") and fragment not in self._anchors_of(path):
            raise BrokenLink(f"no such anchor in {path}")
        kind = "tree" if file.is_dir() else "blob"
        return f"{REPOSITORY}/{kind}/{BRANCH}/{quote(path)}{suffix}"

    def _rewrite(self, page: Page) -> list[str]:
        """Point the page's links where they lead; the broken ones, described."""
        errors = []
        line = 0

        def resolve(target: str, image: bool = False) -> str:
            try:
                return self.resolve(page, target, image)
            except BrokenLink as error:
                errors.append(f"{page.document.source}:{line}: {target}: {error}")
                return target

        def walk(tokens: Sequence[Token]) -> Iterator[Token]:
            for token in tokens:
                yield token
                yield from walk(token.children or [])

        for token in walk(page.tokens):
            if token.map:
                line = token.map[0] + 1
            if token.type == "link_open":
                token.attrSet("href", resolve(str(token.attrGet("href") or "")))
            elif token.type == "image":
                token.attrSet("src", resolve(str(token.attrGet("src") or ""), True))
            elif token.type in ("html_block", "html_inline"):
                token.content = sanitize(token.content, resolve)
        return errors

    def render(self, page: Page) -> str:
        content = str(self.md.renderer.render(page.tokens, self.md.options, {}))
        refuse_active_content(content)
        return content

    def context(self, page: Page, release: str = "") -> dict[str, object]:
        here = page.document
        from_page = posixpath.dirname(here.page)
        toc = page.toc()
        return {
            "title": page.title,
            "label": here.label,
            "description": here.description,
            "canonical": SITE + here.page,
            "root": posixpath.relpath(".", from_page) + "/",
            "content": self.render(page),
            "has_toc": bool(toc),
            "toc": [
                {"level": h.level, "anchor": h.anchor, "text": h.text} for h in toc
            ],
            "pages": [
                {
                    "href": posixpath.relpath(other.document.page, from_page),
                    "label": other.document.label,
                    "current": other is page,
                }
                for other in self.pages.values()
            ],
            "source": here.source,
            "source_url": f"{REPOSITORY}/blob/{BRANCH}/{here.source}",
            "release": release,
        }


# A section tag alone on its line takes the line with it, as in Mustache.
_TAG = re.compile(
    r"^[ \t]*\{\{\s*(?P<alone>[#^/])\s*(?P<section>\w+)\s*\}\}[ \t]*\n"
    r"|\{\{\{\s*(?P<raw>\w+)\s*\}\}\}"
    r"|\{\{\s*(?P<kind>[#^/]?)\s*(?P<name>\w+)\s*\}\}",
    re.MULTILINE,
)


@dataclass
class _Value:
    name: str
    escaped: bool


@dataclass
class _Section:
    name: str
    inverted: bool
    body: list[str | _Value | _Section] = field(default_factory=list)


def _compile(template: str) -> list[str | _Value | _Section]:
    root: list[str | _Value | _Section] = []
    opened: list[_Section] = []
    body = root
    at = 0
    for tag in _TAG.finditer(template):
        body.append(template[at : tag.start()])
        at = tag.end()
        kind = tag["alone"] or tag["kind"]
        name = tag["section"] or tag["name"]
        if tag["raw"]:
            body.append(_Value(tag["raw"], escaped=False))
        elif not kind:
            body.append(_Value(name, escaped=True))
        elif kind == "/":
            if not opened or opened[-1].name != name:
                raise SiteDocsError(f"the template closes {name}, which is not open")
            opened.pop()
            body = opened[-1].body if opened else root
        else:
            section = _Section(name, inverted=kind == "^")
            body.append(section)
            opened.append(section)
            body = section.body
    if opened:
        raise SiteDocsError(f"the template never closes {opened[-1].name}")
    body.append(template[at:])
    return root


def _lookup(scopes: Sequence[Mapping[str, object]], name: str) -> object:
    for scope in reversed(scopes):
        if name in scope:
            return scope[name]
    raise SiteDocsError(f"the template asks for {name}, unknown to this script")


def _fill(
    nodes: Sequence[str | _Value | _Section], scopes: list[Mapping[str, object]]
) -> str:
    out = []
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
            continue
        value = _lookup(scopes, node.name)
        if isinstance(node, _Value):
            out.append(html.escape(str(value)) if node.escaped else str(value))
            continue
        items: list[object]
        if node.inverted:
            items = [] if value else [None]
        elif isinstance(value, list):
            items = value
        else:
            items = [value] if value else []
        for item in items:
            inner = [*scopes, item] if isinstance(item, Mapping) else scopes
            out.append(_fill(node.body, inner))
    return "".join(out)


def fill(template: str, context: Mapping[str, object]) -> str:
    """The template with its tags filled, as Mustache reads them.

    `{{name}}` is the value escaped, `{{{name}}}` as is; `{{#name}}…{{/name}}` shows
    its block once per item of a list, or once for a value that holds;
    `{{^name}}…{{/name}}` shows it for a value that does not. A name this script
    does not know is an error.
    """
    return _fill(_compile(template), [context])


def build(
    source: Path,
    template: Path,
    output: Path,
    release: str = "",
    documents: Sequence[Document] = DOCUMENTS,
) -> list[Path]:
    """Write a page per document and the images they show; the files written."""
    site = Site(source, documents)
    layout = template.read_text(encoding="utf-8")
    rendered = {
        page.document.page: fill(layout, site.context(page, release))
        for page in site.pages.values()
    }
    written = []
    for path, text in rendered.items():
        file = output / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        written.append(file)
    for asset in sorted(site.assets):
        file = output / asset
        file.parent.mkdir(parents=True, exist_ok=True)
        if file.resolve() != (source / asset).resolve():
            shutil.copyfile(source / asset, file)
        written.append(file)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--source", type=Path, default=Path(), help="the checkout holding the documents"
    )
    parser.add_argument(
        "--template", type=Path, required=True, help="the site's page template"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="the site's directory"
    )
    parser.add_argument(
        "--release", default="", help="the release the documents describe (vX.Y.Z)"
    )
    args = parser.parse_args(argv)
    try:
        written = build(args.source, args.template, args.output, args.release)
    except (SiteDocsError, OSError) as error:
        print(f"site-docs: {error}".replace("\n", "\nsite-docs: "), file=sys.stderr)
        return 1
    for file in written:
        print(file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
