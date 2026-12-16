#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Render the application docs into one self-contained HTML page.

    python3 firmware/python/tools/render_docs.py           # writes docs/html/index.html
    python3 firmware/python/tools/render_docs.py --check   # exits 1 if it is stale

Reads firmware/python/docs/AppGuide.md, EnvSensor.md and Actuator.md, in that order, and
writes firmware/python/docs/html/index.html: inline CSS, a sidebar table of
contents, light and dark themes, syntax-highlighted code, no external assets
and no script. The output is deterministic (no timestamps), so the committed
page can be checked for drift (firmware/python/tests/test_docs_html.py).

No dependencies: a small converter for the Markdown these docs use. Headings
(with GitHub's anchors), paragraphs, **bold**, *italic*, `code`, links, fenced
code blocks, bullet and numbered lists (nested by indentation), tables and
blockquotes. A fenced block in python, bash or sh, json, c or make is
highlighted here, by a small tokenizer per language (keywords, strings,
comments, numbers, decorators and directives); text and unnamed blocks are
left plain. A link between the docs becomes an in-page anchor; any other
relative link is re-pointed from docs/html/. A link to an anchor or a file
that does not exist is an error, except a link into docs/html/api/: the API
reference, which Sphinx generates from the stubs separately and which may be
absent from a checkout.
"""

import argparse
import html
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.normpath(os.path.join(HERE, "..", "docs"))
OUT = os.path.join(DOCS, "html", "index.html")
SOURCES = ["AppGuide.md", "EnvSensor.md", "Actuator.md"]
TITLE = "NodeScale Application Guide"
DESCRIPTION = ("How to write, test and ship a MicroPython application for a NodeScale node: "
               "a quick start, the reference sections, the reference application and the actuator.")
# Links into the generated API reference (docs/html/api/), checked only when it exists.
API_PREFIX = "html/api/"


def prefix_of(name):
    return os.path.splitext(name)[0].lower()


# ----------------------------------------------------------------- inline

_CODE = re.compile(r"(`+)(.+?)(?<!`)\1(?!`)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])")
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|])")


def slug(text):
    """GitHub's heading anchor: plain text, lower case, punctuation dropped,
    spaces to hyphens."""
    text = _CODE.sub(lambda m: m.group(2), text)
    text = _LINK.sub(lambda m: m.group(1), text)
    text = text.replace("**", "").replace("*", "")
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


class Renderer:
    def __init__(self, name):
        self.name = name
        self.prefix = prefix_of(name)
        self.ids = []          # every id this document defines
        self.hrefs = []        # (href, where) for every in-page link
        self.files = []        # (path, where) for every link to another file
        self.toc = []          # (level, id, html)
        self._seen = {}

    # Links: another of the three docs becomes an anchor in the page, any
    # other relative path is re-pointed from docs/html/.
    def href(self, url):
        if re.match(r"^[a-z]+:", url):
            return url
        path, _, frag = url.partition("#")
        if path == "":
            target = "#%s-%s" % (self.prefix, frag)
            self.hrefs.append((target, url))
            return target
        if os.path.basename(path) in SOURCES and os.path.dirname(path) == "":
            p = prefix_of(path)
            target = "#%s-%s" % (p, frag) if frag else "#" + p
            self.hrefs.append((target, url))
            return target
        if path.startswith(API_PREFIX):
            # The API reference sits beside this page, in html/api/.
            self.files.append((path, url))
            return url[len("html/"):]
        self.files.append((path, url))
        return "../" + url

    def inline(self, text):
        codes = []

        def keep(s):
            codes.append(s)
            return "\x00%d\x00" % (len(codes) - 1)

        text = _CODE.sub(lambda m: keep("<code>%s</code>" % html.escape(m.group(2), quote=False)), text)
        text = _ESCAPE.sub(lambda m: keep(html.escape(m.group(1), quote=False)), text)
        text = html.escape(text, quote=False)

        def link(m):
            return keep('<a href="%s">%s</a>' % (html.escape(self.href(html.unescape(m.group(2)))),
                                                 self.emphasis(m.group(1))))

        text = _LINK.sub(link, text)
        text = self.emphasis(text)
        while "\x00" in text:
            text = re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)
        return text

    @staticmethod
    def emphasis(text):
        text = _BOLD.sub(r"<strong>\1</strong>", text)
        return _ITALIC.sub(r"<em>\1</em>", text)

    # --------------------------------------------------------------- blocks

    def heading(self, level, text):
        if level == 1:
            hid = self.prefix
        else:
            base = "%s-%s" % (self.prefix, slug(text))
            n = self._seen.get(base, 0)
            self._seen[base] = n + 1
            hid = base if n == 0 else "%s-%d" % (base, n)
        self.ids.append(hid)
        body = self.inline(text)
        if level <= 3:
            self.toc.append((level, hid, body))
        return '<h%d id="%s"><a class="anchor" href="#%s" aria-hidden="true">#</a>%s</h%d>' % (
            level, hid, hid, body, level)

    @staticmethod
    def cells(line):
        """A table row's cells, split on | outside code spans."""
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|") and not line.endswith("\\|"):
            line = line[:-1]
        out, cur, tick, i = [], "", 0, 0
        while i < len(line):
            c = line[i]
            if c == "\\" and i + 1 < len(line) and line[i + 1] == "|":
                cur += "\\|"
                i += 2
                continue
            if c == "`":
                n = len(line[i:]) - len(line[i:].lstrip("`"))
                run = line[i:i + n]
                if tick == 0:
                    tick = n
                elif tick == n:
                    tick = 0
                cur += run
                i += n
                continue
            if c == "|" and tick == 0:
                out.append(cur.strip())
                cur = ""
            else:
                cur += c
            i += 1
        out.append(cur.strip())
        return out

    def table(self, lines):
        head = self.cells(lines[0])
        aligns = []
        for spec in self.cells(lines[1]):
            spec = spec.strip()
            aligns.append("center" if spec.startswith(":") and spec.endswith(":") else
                          "right" if spec.endswith(":") else None)

        def cell(tag, text, i):
            a = aligns[i] if i < len(aligns) else None
            style = ' style="text-align:%s"' % a if a else ""
            return "<%s%s>%s</%s>" % (tag, style, self.inline(text), tag)

        out = ['<div class="table-wrap"><table>', "<thead><tr>"]
        out += [cell("th", c, i) for i, c in enumerate(head)]
        out.append("</tr></thead><tbody>")
        for row in lines[2:]:
            cs = self.cells(row)
            cs += [""] * (len(head) - len(cs))
            out.append("<tr>" + "".join(cell("td", c, i) for i, c in enumerate(cs[:len(head)])) + "</tr>")
        out.append("</tbody></table></div>")
        return "\n".join(out)

    _ITEM = re.compile(r"^( *)([-*+]|\d+[.)])\s+(.*)$")

    def listing(self, lines):
        """lines: the list's lines, its first an item at the least indent."""
        m = self._ITEM.match(lines[0])
        indent = len(m.group(1))
        ordered = m.group(2)[0].isdigit()
        items = []
        for line in lines:
            mi = self._ITEM.match(line)
            if mi and len(mi.group(1)) == indent:
                items.append([mi.group(3)])
            else:
                items[-1].append(line)
        if ordered:
            start = int(re.match(r"\d+", m.group(2)).group(0))
            out = ["<ol>" if start == 1 else '<ol start="%d">' % start]
        else:
            out = ["<ul>"]
        for item in items:
            text, rest = [item[0]], item[1:]
            k = 0
            while k < len(rest) and rest[k].strip() and not self._ITEM.match(rest[k]):
                text.append(rest[k].strip())
                k += 1
            body = self.inline(" ".join(text))
            sub = [l for l in rest[k:]]
            if any(l.strip() for l in sub):
                inner = min(len(l) - len(l.lstrip()) for l in sub if l.strip())
                body += "\n" + self.blocks([l[inner:] for l in sub])
            out.append("<li>%s</li>" % body)
        out.append("</ol>" if ordered else "</ul>")
        return "\n".join(out)

    def blocks(self, lines):
        out = []
        i = 0
        n = len(lines)
        while i < n:
            line = lines[i]
            if not line.strip():
                i += 1
                continue
            fence = re.match(r"^(\s*)(```+|~~~+)\s*([\w+-]*)\s*$", line)
            if fence:
                ind, mark, lang = fence.groups()
                body = []
                i += 1
                while i < n and not lines[i].strip().startswith(mark):
                    l = lines[i]
                    body.append(l[len(ind):] if l.startswith(ind) else l.lstrip())
                    i += 1
                i += 1
                cls = ' class="language-%s"' % lang if lang else ""
                out.append("<pre><code%s>%s</code></pre>" % (cls, highlight(lang, "\n".join(body))))
                continue
            h = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
            if h:
                out.append(self.heading(len(h.group(1)), h.group(2)))
                i += 1
                continue
            if line.lstrip().startswith("|") and i + 1 < n and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
                j = i
                while j < n and lines[j].lstrip().startswith("|"):
                    j += 1
                out.append(self.table(lines[i:j]))
                i = j
                continue
            if line.lstrip().startswith(">"):
                j = i
                quote = []
                while j < n and lines[j].lstrip().startswith(">"):
                    quote.append(re.sub(r"^\s*>\s?", "", lines[j]))
                    j += 1
                out.append("<blockquote>\n%s\n</blockquote>" % self.blocks(quote))
                i = j
                continue
            if self._ITEM.match(line):
                indent = len(line) - len(line.lstrip())
                j = i + 1
                while j < n:
                    l = lines[j]
                    if not l.strip():
                        # A blank line ends the list unless an indented line
                        # or another item follows.
                        k = j + 1
                        while k < n and not lines[k].strip():
                            k += 1
                        if k < n and (len(lines[k]) - len(lines[k].lstrip()) > indent or
                                      (self._ITEM.match(lines[k]) and
                                       len(lines[k]) - len(lines[k].lstrip()) == indent)):
                            j = k
                            continue
                        break
                    lind = len(l) - len(l.lstrip())
                    if lind < indent or (lind == indent and not self._ITEM.match(l)):
                        if lind == indent and not self._ITEM.match(l) and not re.match(r"^(#|```|\||>)", l.lstrip()):
                            j += 1   # a lazy continuation line
                            continue
                        break
                    if re.match(r"^(#{1,6}\s|```|~~~)", l.lstrip()) and lind <= indent:
                        break
                    j += 1
                out.append(self.listing([l for l in lines[i:j] if l.strip()]))
                i = j
                continue
            j = i
            para = []
            while j < n and lines[j].strip() and not re.match(r"^\s*(#{1,6}\s|```|~~~|>|\|)", lines[j]) \
                    and not (j > i and self._ITEM.match(lines[j])):
                para.append(lines[j].strip())
                j += 1
            out.append("<p>%s</p>" % self.inline(" ".join(para)))
            i = j
        return "\n".join(out)

    def render(self, text):
        body = self.blocks(text.split("\n"))
        return '<article class="doc" id="doc-%s">\n%s\n</article>' % (self.prefix, body)


# --------------------------------------------------------------- highlight
#
# A small tokenizer per language, run at render time so the page needs no
# script. Each language is an ordered list of (class, pattern); the first
# pattern that matches at a position wins, and a word that matches none is
# left plain. Classes: k keyword, s string, c comment, n number or constant,
# d decorator, directive or preprocessor line, v variable or key.

_PY_KEYWORDS = {
    "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del", "elif",
    "else", "except", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda",
    "nonlocal", "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
}
_PY_CONSTANTS = {"True", "False", "None"}
_SH_KEYWORDS = {
    "if", "then", "else", "elif", "fi", "for", "while", "until", "do", "done", "case", "esac", "in",
    "function", "return", "export", "local", "cd", "exit",
}
_C_KEYWORDS = {
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else", "enum",
    "extern", "float", "for", "goto", "if", "inline", "int", "long", "register", "return", "short",
    "signed", "sizeof", "static", "struct", "switch", "typedef", "union", "unsigned", "void",
    "volatile", "while", "bool", "true", "false", "NULL", "size_t", "uint8_t", "uint16_t",
    "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t", "mp_obj_t",
}
_MAKE_KEYWORDS = {
    "include", "ifeq", "ifneq", "ifdef", "ifndef", "else", "endif", "define", "endef", "override",
    "export", "-include",
}
_JSON_CONSTANTS = {"true", "false", "null"}

_NUMBER = r"\b(?:0[xX][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[uUlLfF]*\b"
_WORD = r"[A-Za-z_][\w]*"

_LANGS = {
    "python": [
        ("c", r"#[^\n]*"),
        ("s", r"(?<![\w])(?:[rRbBfFuU]{1,2})?(?:\"{3}[\s\S]*?\"{3}|'{3}[\s\S]*?'{3}|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*')"),
        ("d", r"@[A-Za-z_][\w.]*"),
        ("n", _NUMBER),
        ("w", _WORD),
    ],
    "sh": [
        ("c", r"(?:(?<=\s)|^)#[^\n]*"),
        ("s", r"\"(?:\\.|[^\"\\])*\"|'[^']*'"),
        ("v", r"\$\{[^}\n]*\}|\$\([^)\n]*\)|\$[A-Za-z_]\w*"),
        ("w", r"-?[A-Za-z_][\w-]*"),
    ],
    "json": [
        ("v", r"\"(?:\\.|[^\"\\\n])*\"(?=\s*:)"),
        ("s", r"\"(?:\\.|[^\"\\\n])*\""),
        ("n", r"-?" + _NUMBER),
        ("w", _WORD),
    ],
    "c": [
        ("c", r"//[^\n]*|/\*[\s\S]*?\*/"),
        ("d", r"(?:^|(?<=\n))[ \t]*#[ \t]*\w+"),
        ("s", r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])+'"),
        ("n", _NUMBER),
        ("w", _WORD),
    ],
    "make": [
        ("c", r"#[^\n]*"),
        ("v", r"\$\([^)\n]*\)|\$\{[^}\n]*\}|\$[@<^]"),
        ("w", r"-?[A-Za-z_][\w-]*"),
    ],
}
_LANGS["bash"] = _LANGS["sh"]
_LANGS["shell"] = _LANGS["sh"]
_LANGS["py"] = _LANGS["python"]
_LANGS["makefile"] = _LANGS["make"]
_WORDS = {
    "python": (_PY_KEYWORDS, _PY_CONSTANTS),
    "py": (_PY_KEYWORDS, _PY_CONSTANTS),
    "sh": (_SH_KEYWORDS, set()),
    "bash": (_SH_KEYWORDS, set()),
    "shell": (_SH_KEYWORDS, set()),
    "json": (set(), _JSON_CONSTANTS),
    "c": (_C_KEYWORDS, set()),
    "make": (_MAKE_KEYWORDS, set()),
    "makefile": (_MAKE_KEYWORDS, set()),
}
_COMPILED = {}


def _tokenizer(lang):
    if lang not in _COMPILED:
        _COMPILED[lang] = re.compile("|".join("(?P<%s%d>%s)" % (cls, i, pat)
                                              for i, (cls, pat) in enumerate(_LANGS[lang])))
    return _COMPILED[lang]


def highlight(lang, code):
    """The code block's HTML: escaped, with its tokens in <span class="t?">."""
    lang = (lang or "").lower()
    if lang not in _LANGS:
        return html.escape(code, quote=False)
    keywords, constants = _WORDS[lang]
    out, pos = [], 0
    for m in _tokenizer(lang).finditer(code):
        out.append(html.escape(code[pos:m.start()], quote=False))
        text = m.group(0)
        cls = m.lastgroup[0]
        if cls == "w":
            cls = "k" if text in keywords else "n" if text in constants else None
        esc = html.escape(text, quote=False)
        out.append('<span class="t%s">%s</span>' % (cls, esc) if cls else esc)
        pos = m.end()
    out.append(html.escape(code[pos:], quote=False))
    return "".join(out)


# -------------------------------------------------------------------- page

CSS = """
:root {
  --bg: #fbfaf8; --surface: #ffffff; --sidebar: #f3f1ed; --text: #1f2328; --muted: #5b636d;
  --border: #dedad3; --accent: #0b6e69; --accent-soft: #e3f1ef; --code-bg: #f1eee8;
  --pre-bg: #f5f3ef; --row: #faf8f5;
  --tk: #8a3ffc; --ts: #0a7a32; --tc: #6e7781; --tn: #b35900; --td: #0b6e9c; --tv: #a3268f;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #15181c; --surface: #1b1f24; --sidebar: #1b1f24; --text: #e4e6e9; --muted: #9aa3ad;
    --border: #2f353d; --accent: #5cc8bf; --accent-soft: #1d3633; --code-bg: #262b32;
    --pre-bg: #1f242a; --row: #1d2126;
    --tk: #c4a7ff; --ts: #8fd18f; --tc: #8b949e; --tn: #f0a868; --td: #7cc4f0; --tv: #f08fd8;
    color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #15181c; --surface: #1b1f24; --sidebar: #1b1f24; --text: #e4e6e9; --muted: #9aa3ad;
  --border: #2f353d; --accent: #5cc8bf; --accent-soft: #1d3633; --code-bg: #262b32;
  --pre-bg: #1f242a; --row: #1d2126;
  --tk: #c4a7ff; --ts: #8fd18f; --tc: #8b949e; --tn: #f0a868; --td: #7cc4f0; --tv: #f08fd8;
  color-scheme: dark;
}
* { box-sizing: border-box; }
html { scroll-padding-top: 1rem; -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.6 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}
.layout { display: flex; align-items: flex-start; }
.toc {
  position: sticky; top: 0; flex: 0 0 18rem; height: 100vh; overflow-y: auto;
  padding: 1.25rem 1rem 2rem; background: var(--sidebar); border-right: 1px solid var(--border);
  font-size: 0.875rem; line-height: 1.4;
}
.toc .title { font-weight: 700; font-size: 1rem; margin: 0 0 1rem; }
.toc ul { list-style: none; margin: 0; padding: 0; }
.toc li { margin: 0; }
.toc a { display: block; padding: 0.2rem 0.5rem; border-radius: 4px; color: var(--text); text-decoration: none; }
.toc a:hover { background: var(--accent-soft); color: var(--accent); }
.toc .l1 { margin-top: 1rem; }
.toc .l1 > a { font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; font-size: 0.75rem; color: var(--muted); }
.toc .l3 > a { padding-left: 1.25rem; color: var(--muted); }
main { flex: 1 1 auto; min-width: 0; padding: 2rem 2.5rem 4rem; }
.doc { max-width: 52rem; margin: 0 auto 4rem; }
.doc + .doc { border-top: 2px solid var(--border); padding-top: 2rem; }
h1, h2, h3, h4 { line-height: 1.25; position: relative; }
h1 { font-size: 2rem; margin: 0 0 1rem; }
h2 { font-size: 1.45rem; margin: 2.5rem 0 0.75rem; padding-bottom: 0.3rem; border-bottom: 1px solid var(--border); }
h3 { font-size: 1.15rem; margin: 2rem 0 0.5rem; }
h4 { font-size: 1rem; margin: 1.5rem 0 0.5rem; }
.anchor { position: absolute; left: -1.1em; padding-right: 0.3em; color: var(--muted); opacity: 0; text-decoration: none; font-weight: 400; }
h1:hover .anchor, h2:hover .anchor, h3:hover .anchor, h4:hover .anchor { opacity: 1; }
p, ul, ol, blockquote, pre, .table-wrap { margin: 0 0 1rem; }
ul, ol { padding-left: 1.5rem; }
li { margin: 0.25rem 0; }
li > ul, li > ol { margin: 0.25rem 0 0; }
a { color: var(--accent); text-underline-offset: 2px; }
code {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  font-size: 0.875em; background: var(--code-bg); padding: 0.1em 0.3em; border-radius: 4px;
  overflow-wrap: break-word;
}
pre {
  background: var(--pre-bg); border: 1px solid var(--border); border-radius: 6px;
  padding: 0.85rem 1rem; overflow-x: auto; line-height: 1.45;
}
pre code { background: none; padding: 0; font-size: 0.85rem; overflow-wrap: normal; }
.tk { color: var(--tk); font-weight: 600; }
.ts { color: var(--ts); }
.tc { color: var(--tc); font-style: italic; }
.tn { color: var(--tn); }
.td { color: var(--td); }
.tv { color: var(--tv); }
blockquote { border-left: 4px solid var(--accent); margin-left: 0; padding: 0.25rem 1rem; color: var(--muted); }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: 0.9rem; background: var(--surface); }
th, td { border: 1px solid var(--border); padding: 0.45rem 0.6rem; text-align: left; vertical-align: top; }
th { background: var(--sidebar); font-weight: 600; }
tbody tr:nth-child(even) { background: var(--row); }
strong { font-weight: 650; }
@media (max-width: 900px) {
  .layout { display: block; }
  .toc { position: static; height: auto; max-height: 50vh; border-right: 0; border-bottom: 1px solid var(--border); }
  .toc .l3 { display: none; }
  main { padding: 1.25rem 16px 3rem; }
  h1 { font-size: 1.6rem; }
  .anchor { display: none; }
}
@media print {
  .toc { display: none; }
  main { padding: 0; }
}
"""


def build():
    """The page, and a list of problems (broken anchors or file links)."""
    docs, problems = [], []
    renderers = []
    for name in SOURCES:
        with open(os.path.join(DOCS, name), encoding="utf-8") as f:
            r = Renderer(name)
            docs.append(r.render(f.read()))
            renderers.append(r)
    ids = {i for r in renderers for i in r.ids}
    for r in renderers:
        for target, url in r.hrefs:
            if target[1:] not in ids:
                problems.append("%s: no anchor for link %s" % (r.name, url))
        for path, url in r.files:
            if path.startswith(API_PREFIX) and not os.path.exists(os.path.join(DOCS, API_PREFIX, "index.html")):
                continue   # the API reference is not built in this checkout
            if not os.path.exists(os.path.normpath(os.path.join(DOCS, path))):
                problems.append("%s: no file for link %s" % (r.name, url))

    toc = ['<nav class="toc" aria-label="Contents">', '<p class="title">Contents</p>', "<ul>"]
    for r in renderers:
        for level, hid, body in r.toc:
            plain = re.sub(r'<a class="anchor"[^>]*>#</a>', "", body)
            toc.append('<li class="l%d"><a href="#%s">%s</a></li>' % (level, hid, plain))
    toc += ["</ul>", "</nav>"]

    page = "\n".join([
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title>" % html.escape(TITLE),
        '<meta name="description" content="%s">' % html.escape(DESCRIPTION),
        "<!-- Generated by firmware/python/tools/render_docs.py from %s. Do not edit: edit the Markdown"
        " and run the script. -->" % ", ".join(SOURCES),
        "<style>%s</style>" % CSS,
        "</head>",
        "<body>",
        '<div class="layout">',
        "\n".join(toc),
        "<main>",
        "\n".join(docs),
        "</main>",
        "</div>",
        "</body>",
        "</html>",
        "",
    ])
    return page, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if the committed page is stale")
    args = ap.parse_args(argv)
    page, problems = build()
    for p in problems:
        print("render_docs: " + p, file=sys.stderr)
    if problems:
        return 2
    if args.check:
        try:
            with open(OUT, encoding="utf-8") as f:
                current = f.read()
        except OSError:
            current = None
        if current != page:
            print("render_docs: %s is stale; run python3 firmware/python/tools/render_docs.py"
                  % os.path.relpath(OUT), file=sys.stderr)
            return 1
        return 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print("wrote %s" % os.path.relpath(OUT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
