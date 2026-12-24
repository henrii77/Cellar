"""Render only trusted minihtml tags from the Markdown syntax tree."""

from functools import lru_cache
from html import escape, unescape
import re

from .text_layout import wrap_text

STYLE = """<style>
div.cellmd {font-family:system; font-size:1.03rem; padding:0 0.75rem; margin:0}
.cellmd p {margin:0.4rem 0}
.cellmd h1 {font-size:1.5rem; margin:0.45rem 0}
.cellmd h2 {font-size:1.3rem; margin:0.4rem 0}
.cellmd h3 {font-size:1.14rem; margin:0.35rem 0}
.cellmd ul,.cellmd ol {margin:0.35rem 0 0.35rem 1.5rem; padding:0}
.cellmd li {margin:0.12rem 0}
.cellmd code,.cellmd pre {font-family:monospace; font-size:0.93rem; background-color:color(var(--foreground) a(0.08))}
.cellmd pre {padding:0.55rem; margin:0.45rem 0}
.cellmd div.quote {border-left:3px solid var(--bluish); padding-left:0.8rem; margin:0.45rem 0}
</style>"""


@lru_cache(maxsize=64)
def render_markdown(source, columns):
    from mdpopups.marko import Markdown, MarkoExtension
    from mdpopups.marko.inline import InlineElement

    class Equation(InlineElement):
        # Match before emphasis and line breaks can consume LaTeX syntax.
        # Escaped dollars, prices and code spans stay literal.
        pattern = re.compile(
            r"(?<![\\$])(\$\$(?:[^$]|(?<=\\)\$)+?\$\$"
            r"|\$(?![\s$])(?:[^$\n]|(?<=\\)\$)+?(?<![\s\\])\$(?![\d$]))"
        )
        priority = 6

    def render(node, width):
        kind = type(node).__name__
        if kind in ("LinkRefDef", "BlankLine"):
            return ""
        if kind == "Equation":
            return "<math>" + escape(node.children) + "</math>"
        if kind == "HTMLBlock":
            return "<pre>" + wrap_text(node.body, max(1, width - 5)) + "</pre>"
        if kind == "LineBreak":
            return " " if node.soft else "<br>"
        if kind == "ThematicBreak":
            return '<div style="border-top:1px solid color(var(--foreground) a(0.25))"></div>'
        if kind in ("CodeBlock", "FencedCode"):
            raw = "".join(child.children for child in node.children)
            return "<pre>" + wrap_text(raw.rstrip("\n"), max(1, width - 5)) + "</pre>"
        tag = {
            "Paragraph": "p",
            "StrongEmphasis": "strong",
            "Emphasis": "em",
            "CodeSpan": "code",
            "ListItem": "li",
            "Quote": "div",
        }.get(kind)
        attrs = ""
        if kind in ("Heading", "SetextHeading"):
            tag = "h%d" % min(node.level, 3)
            width = int(width / 1.55)
        elif kind == "List":
            tag = "ol" if node.ordered else "ul"
            width -= 4
        elif kind == "Quote":
            attrs = ' class="quote"'
            width -= 3
        elif kind in ("Link", "AutoLink") and re.match(r"^https?://[^\s]+$", node.dest, re.I):
            tag = "a"
            attrs = ' href="' + escape(node.dest) + '"'
        if isinstance(node.children, str):
            value = unescape(node.children) if kind == "RawText" else node.children
            # minihtml wraps prose at spaces but a long URL can widen the view.
            body = re.sub(r"\S+", lambda m: wrap_text(m[0], max(1, width)), value)
        else:
            body = "".join(render(child, width) for child in node.children)
        if kind == "Image":
            return "<em>" + (body or "Image") + "</em>"
        if tag:
            return f"<{tag}{attrs}>{body}</{tag}>"
        return body

    parser = Markdown(extensions=[MarkoExtension(elements=[Equation])])
    return render(parser.parse(source), max(1, columns - 5))


def fill_equations(markup, columns, available, fetch):
    """Replace internal markers after parsing so cached Markdown stays independent of theme."""

    def replace(match):
        raw = unescape(match[1])
        block = raw.startswith("$$")
        formula = raw[2:-2] if block else raw[1:-1]
        image = fetch(" ".join(formula.strip().splitlines()), block)
        if not image.get("image"):
            return "<code>" + wrap_text(raw, max(1, columns - 6)) + "</code>"
        width = max(1, min(available, round(image["width"] / 2)))
        height = max(1, round(image["height"] * width / image["width"]))
        tag = (
            f'<img width="{width}" height="{height}" src="data:image/png;base64,{image["image"]}">'
        )
        if block:
            inset = (available - width) // 2
            return f'<div style="padding:0.55rem 0 0.55rem {inset}px">{tag}</div>'
        return tag

    return re.sub(r"<math>(.*?)</math>", replace, markup, flags=re.S)
