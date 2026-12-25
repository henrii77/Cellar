"""Plan a notebook frame, then update only cells whose inputs changed."""

import sublime

from ..core.notebook import text
from ..core.runtime import SETTING, pref
from ..markdown_preview import STYLE, fill_equations, render_markdown
from ..notebook_colors import blend
from .decorations import Decorations, rect
from .images import execution_badge, solid_image
from .layout import INLINE, Layout
from .outputs import CSS, Outputs
from .plan import CellPlan, PlanIndex

R = sublime.Region


class Renderer:
    def __init__(self, doc):
        self.doc = doc
        self.view = doc.view
        self.index = PlanIndex()
        self.cells = {}
        self.outputs = Outputs(doc.session, self.index)
        self.layout = None
        self.last_painted = set()
        self.viewport_height = 0

    def measure(self):
        v = self.view
        current_fold = max(0, -v.settings().get("margin", -INLINE) - INLINE)
        return Layout.measure(
            v.viewport_extent()[0] - INLINE - current_fold,
            v.line_height(),
            v.em_width(),
            bool(self.doc.markdown_previews),
            sublime.load_settings(SETTING),
        )

    def clear(self):
        for key, layer in self.cells.items():
            layer.dispose()
            self.outputs.forget(key)
        self.cells.clear()
        self.index.previous.clear()
        self.outputs.collect()

    def sync_folds(self):
        d, v = self.doc, self.view
        if not d.markdown_previews:
            return
        folds = {(r.begin(), r.end()) for r in v.folded_regions()}
        visible = {}
        for key, _, start, end in d.model.parts:
            if key not in d.markdown_previews:
                continue
            source = text(d.model.cells[key]["source"])
            if (
                not pref("markdown_preview", True)
                or source != d.markdown_previews[key]
                or (key == d.active_cell and not v.is_read_only())
            ):
                d.edit_markdown(key)
                continue
            if (start - 1, end) in folds or v.fold(R(start - 1, end)):
                visible[key] = source
        d.markdown_previews = visible

    def plans(self):
        d = self.doc
        session = d.session
        for key, _, start, end in d.model.parts:
            cell = d.model.cells[key]
            yield CellPlan(
                key,
                text(cell["source"]),
                cell["cell_type"],
                key == d.active_cell,
                key in d.markdown_previews,
                key in d.folded,
                cell.get("execution_count"),
                (session.running == key, key in session.queued, key in session.failed),
                tuple(pt - start for pt in d.empty_carets if start <= pt <= end),
                key == d.model.parts[-1][0],
                session.revisions[key],
            )

    def draw(self):
        d, v = self.doc, self.view
        self.viewport_height = int(v.viewport_extent()[1])
        if d.invalid:
            d.clear_marker()
            self.clear()
            return
        d.active_cell = d.current()
        d.empty_carets = d.empty_line_carets()
        self.sync_folds()
        layout = self.measure()
        if layout != self.layout:
            self.layout = layout
            v.settings().set("margin", -INLINE - layout.fold)
            if d.scheme_files:
                v.settings().set("rulers", layout.ruler)
        foreground = v.style()["foreground"]
        self.theme = dict(foreground=foreground, background=d.canvas, width=layout.output_width)
        self.edge = blend(d.canvas, foreground, 0.18) if layout.border else d.source_bg
        gutter = bool(v.settings().get("gutter"))
        context = (
            layout,
            d.canvas,
            d.source_bg,
            d.marker_color,
            foreground,
            v.settings().get("color_scheme"),
            gutter,
            v.is_read_only(),
            v.settings().get("tab_size"),
        )
        plans, changed, removed = self.index.diff(self.plans(), context)
        for key in removed:
            self.cells.pop(key).dispose()
            self.outputs.forget(key)
        for key, head, start, end in d.model.parts:
            if key not in changed:
                continue
            if key not in self.cells:
                self.cells[key] = Decorations(v, key)
            self.outputs.dependencies[key] = set()
            self.paint(plans[key], head, start, end, gutter)
        self.last_painted = changed
        self.index.commit(plans, context)
        self.outputs.collect()
        key, _, _, end = d.model.parts[-1]
        self.cells[key].fill_viewport(end + 1)
        if v.settings().get("cellar_command") and getattr(d, "align_pending", False):
            d.align_pending = False
            d.align_cell()

    def navigate(self, key, href):
        if href.lower().startswith(("https://", "http://")):
            sublime.run_command("open_url", {"url": href})
        elif href.startswith("copy-"):
            self.doc.copy(key, int(href[5:]))
        elif href.startswith("columns-"):
            _, index, anchor = href.split("-")
            self.outputs.table_anchors[key, int(index)] = int(anchor)
            self.index.dirty.add(key)
            self.doc.schedule()

    def markdown(self, plan):
        layout = self.layout

        def equation(formula, block):
            return self.outputs.preview(
                plan.key,
                "render",
                output={},
                equation=formula,
                size=round(layout.em * (1.5 if block else 1.25)),
                color=self.theme["foreground"][:7],
            )

        return fill_equations(
            render_markdown(plan.source, layout.columns),
            layout.columns,
            max(1, layout.output_width - 16),
            equation,
        )

    def paint(self, plan, head, start, end, gutter):
        d, v, g = self.doc, self.view, self.layout
        key = plan.key
        cell = d.model.cells[key]
        panels, lines = [], []
        fold = None
        active = plan.active and not gutter and g.stripe_width > 0
        if plan.active and gutter and v.is_read_only():
            state = (key, v.change_count())
            if state != getattr(d, "marker_state", None):
                v.set_reference_document(
                    v.substr(R(0, head)) + "\u2064" + v.substr(R(end + 1, v.size()))
                )
                d.marker_state = state

        def stripe(body):
            if not active:
                return body
            return (
                f'<div style="margin-left:{g.stripe_left}px;border-left:{g.stripe_width}px solid '
                f'{d.marker_color};padding-left:{g.origin - g.stripe_left - g.stripe_width}px">{body}</div>'
            )

        top = g.top if head == 0 else 0
        canvas_style = f"background-color:{d.canvas};margin-right:-{INLINE + 1}px"
        canvas_width = f'<div style="font-size:1px">{rect(g.total, 1, d.canvas)}</div>'

        def inline(pt, body, click=None):
            panels.append(sublime.Phantom(R(pt), body, sublime.LAYOUT_INLINE, click))

        def panel(pt, body):
            inline(
                pt,
                f'<body style="{canvas_style};padding-top:{top if pt == head else 0}px">{CSS}{body}{canvas_width}</body>',
                lambda href: self.navigate(key, href),
            )

        stroke = rect(1, g.height, self.edge)
        margin = f"margin:0 {g.margin}px 0 {0 if active else g.origin}px;"
        spacer = None
        if plan.preview:
            preview = f'<div class="cellmd" style="{margin}padding:{g.padding + 1}px">{self.markdown(plan)}</div>'
            panel(head, STYLE + stripe(preview))
            fold = R(head, end)
            inline(end, f"<body>{rect(g.fold_spacer, g.height, d.canvas)}</body>")
            footer = "<div>&nbsp;</div>"
        else:
            left = rect(g.origin, g.height, d.canvas)
            if active:
                left = (
                    rect(g.stripe_left, g.height, d.canvas)
                    + rect(g.stripe_width, g.height, d.marker_color)
                    + rect(g.origin - g.stripe_left - g.stripe_width, g.height, d.canvas)
                )
            header = solid_image(g.frame, g.height, d.source_bg, self.edge)
            inline(
                head + 1,
                f'<body style="{canvas_style};padding-top:{top}px">{left}{header}{rect(g.margin, g.height, d.canvas)}</body>',
            )
            spacer = f"<body>{left}{stroke}{rect(g.padding - INLINE, g.height, d.source_bg)}</body>"
            lines = v.lines(R(start, end + 1))
            for line in lines:
                inline(line.a, spacer)
            badge = execution_badge(cell, *plan.execution) if plan.kind == "code" else "&nbsp;"
            footer = stripe(
                f'<div style="{margin}padding:3px {g.padding}px 0;background-color:{d.source_bg};'
                f'border-left:1px solid {self.edge};border-right:1px solid {self.edge};border-bottom:1px solid {self.edge}">'
                f'{badge}<div style="font-size:1px">{rect(g.inner, 1, d.source_bg)}</div></div>'
            )
        content = self.outputs.render(
            key, [] if plan.folded else cell.get("outputs", []), self.theme, g
        )
        if content:
            content = f'<div style="padding-left:{g.text_left}px">{content}</div>'
        elif not plan.last and not plan.preview:
            content = '<div style="font-size:0.48rem">&nbsp;</div>'
        panel(end + 1, footer + content)
        self.cells[key].paint(g, panels, lines, spacer, stroke, d.canvas, set(d.empty_carets), fold)
