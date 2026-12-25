"""Plan a notebook frame, then update only cells whose inputs changed."""

from time import monotonic

import sublime

from ..core.notebook import text
from ..core.runtime import SETTING, pref
from ..markdown_preview import STYLE, fill_equations, render_markdown
from ..notebook_colors import blend
from .decorations import Decorations, rect
from .frames import BUDGET, visible_range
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
        self.ruler = None
        self.pending = {}
        self.deferred = set()
        self.output_html = {}
        self.position = None
        self.last_region = None

    def measure(self, width=None):
        v = self.view
        current_fold = max(0, -v.settings().get("margin", -INLINE) - INLINE)
        return Layout.measure(
            (v.viewport_extent()[0] if width is None else width) - INLINE - current_fold,
            v.line_height(),
            v.em_width(),
            bool(self.doc.markdown_previews),
            sublime.load_settings(SETTING),
        )

    def clear(self):
        for key, layer in self.cells.items():
            layer.dispose()
            self.outputs.forget(key)
        self.position = None
        self.cells.clear()
        self.pending.clear()
        self.deferred.clear()
        self.output_html.clear()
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

    def remember_position(self):
        v = self.view
        y = v.viewport_position()[1]
        if self.position and self.position[:2] == (y, v.change_count()):
            return
        point = v.visible_region().begin()
        self.position = (y, v.change_count(), point, v.text_to_layout(point)[1] - y)

    def resize(self, size):
        """Reuse committed plans until the width settles or content changes."""
        self.viewport_height = size[1]
        layout = self.measure(size[0])
        if layout == self.layout:
            if self.doc.motion.until:
                self.track_scroll()
            self.fill()
            return
        self.apply_layout(layout)
        self.theme["width"] = layout.output_width
        self.drain(resizing=True)

    def track_scroll(self):
        region = self.view.visible_region()
        if self.last_region != (region.begin(), region.end()):
            self.drain(resizing=True)

    def apply_layout(self, layout):
        v, d = self.view, self.doc
        if layout != self.layout:
            self.layout = layout
            margin = -INLINE - layout.fold
            if v.settings().get("margin") != margin:
                v.settings().set("margin", margin)
        # A settings write invalidates Sublime's whole view. Row annotations
        # cover the moving edge until the viewport-wide ruler can settle.
        ruler = [] if d.motion.until else layout.ruler
        if d.scheme_files and ruler != self.ruler:
            self.ruler = ruler
            v.settings().set("rulers", ruler)

    def draw(self, *, settled=False):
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
        self.apply_layout(layout)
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
            v.settings().get("font_face"),
        )
        plans, changed, removed = self.index.diff(self.plans(), context)
        for key in removed:
            layer = self.cells.pop(key, None)
            if layer:
                layer.dispose()
            self.pending.pop(key, None)
            self.deferred.discard(key)
            self.output_html.pop(key, None)
            self.outputs.forget(key)
        if not d.motion.until:
            changed.update(self.deferred)
            self.deferred.clear()
        for key in self.index.dirty:
            self.output_html.pop(key, None)
        self.index.commit(plans, context)
        self.gutter = gutter
        # A source edit may shift pending cells even if their plans match.
        for part in d.model.parts:
            if part[0] in changed or part[0] in self.pending:
                self.pending[part[0]] = part
        self.drain(settled=settled)
        if v.settings().get("cellar_command") and getattr(d, "align_pending", False):
            d.align_pending = False
            d.align_cell()

    def drain(self, resizing=False, settled=False):
        """Keep old layers mounted until their replacements can be drawn."""
        v, d = self.view, self.doc
        parts = d.model.parts
        region = v.visible_region()
        first = region.begin()
        self.last_region = (first, region.end())
        x, y = v.viewport_position()
        if (
            (settled or d.motion.until)
            and self.position
            and self.position[:2] == (y, v.change_count())
        ):
            _, _, point, offset = self.position
        else:
            point = first
            offset = v.text_to_layout(point)[1] - y
        painted = set()

        def update(part):
            key, head, start, end = part
            self.pending.pop(key, None)
            if key not in self.cells:
                self.cells[key] = Decorations(v, key)
            self.paint(self.index.previous[key], head, start, end, self.gutter)
            painted.add(key)

        deadline = monotonic() + BUDGET
        if resizing or (settled and self.pending):
            # Native wrapping has already moved the old visible region. Paint
            # from the saved reading position and remeasure after each cell.
            start = visible_range(parts, point, point, 0).start
            update(parts[start])
            bottom = v.text_to_layout(point)[1] - offset + self.viewport_height
            for i in range(start + 1, len(parts)):
                if v.text_to_layout(parts[i][1])[1] >= bottom:
                    break
                update(parts[i])
        else:
            for i in visible_range(parts, first, region.end()):
                key = parts[i][0]
                if key in self.pending:
                    update(parts[i])
        if not d.motion.until:
            while self.pending and (not painted or monotonic() < deadline):
                update(next(iter(self.pending.values())))
        self.last_painted = painted
        if not self.pending and not resizing:
            self.outputs.collect()
        self.fill()
        if not d.motion.until and painted:
            self.position = None
        if painted and y > 0 and not getattr(d, "align_pending", False):
            target = max(0, v.text_to_layout(point)[1] - offset)
            if abs(target - y) >= 1:
                v.set_viewport_position((x, target), False)
            if d.motion.until:
                self.position = (target, v.change_count(), point, offset)

    def fill(self):
        key, _, _, end = self.doc.model.parts[-1]
        if key in self.cells and key not in self.pending:
            self.cells[key].fill_viewport(end + 1)

    def content(self, plan, cell):
        key = plan.key
        if plan.folded or not cell.get("outputs"):
            self.output_html.pop(key, None)
            return ""
        signature = (
            plan.output_revision,
            self.layout.output_width,
            self.layout.em,
            self.doc.canvas,
            self.theme["foreground"],
        )
        cached = self.output_html.get(key)
        if cached and signature == cached[0]:
            return cached[1]
        if self.doc.motion.until and cached and cached[0][0] == plan.output_revision:
            self.deferred.add(key)
            return self.outputs.resized(key, self.layout.output_width, cached[1])
        self.outputs.dependencies[key] = set()
        body = self.outputs.render(key, cell["outputs"], self.theme, self.layout)
        self.output_html[key] = (signature, body)
        return body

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
        if plan.preview or not cell.get("outputs") or plan.folded:
            self.outputs.dependencies[key] = set()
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
        content = self.content(plan, cell)
        if content:
            content = f'<div style="padding-left:{g.text_left}px">{content}</div>'
        elif not plan.last and not plan.preview:
            content = '<div style="font-size:0.48rem">&nbsp;</div>'
        panel(end + 1, footer + content)
        moving = bool(d.motion.until)
        if moving:
            self.deferred.add(key)
        self.cells[key].paint(
            g,
            panels,
            lines,
            spacer,
            stroke,
            d.canvas,
            set(d.empty_carets),
            fold,
            (
                g,
                plan.source,
                plan.kind,
                v.settings().get("tab_size"),
                v.settings().get("font_face"),
                gutter,
            ),
            moving,
        )
