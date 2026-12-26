"""Plan a notebook frame, then update only cells whose inputs changed."""

from time import monotonic

import sublime

from ..core.notebook import text
from ..core.runtime import SETTING, pref
from .markdown_preview import STYLE, fill_equations, render_markdown
from .notebook_colors import blend
from .decorations import Decorations, rect
from .frames import BUDGET, PREFETCH, WINDOW_THRESHOLD, visible_range
from .images import execution_badge, solid_image
from .layout import CANVAS_OVERLAP, INLINE, Layout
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
        self.markdown_pages = {}
        self.window = range(0)
        self.scroll = None
        self.scroll_until = 0

    def measure(self):
        v = self.view
        current_fold = max(0, -v.settings().get("margin", -INLINE) - INLINE)
        # Sublime's fold icon changes in discrete steps with the font size.
        # The folded endpoint gives its actual advance before the preview.
        fold_width = 0
        if self.doc.markdown_previews:
            for _, _, _, end in self.doc.model.parts.selected(self.doc.markdown_previews):
                fold_width = v.text_to_layout(end + 1)[0]
                break
        return Layout.measure(
            v.viewport_extent()[0] - INLINE - current_fold,
            v.line_height(),
            v.em_width(),
            fold_width,
            sublime.load_settings(SETTING),
        )

    def clear(self):
        for key, layer in self.cells.items():
            layer.dispose()
            self.outputs.forget(key)
        self.cells.clear()
        self.pending.clear()
        self.deferred.clear()
        self.output_html.clear()
        self.markdown_pages.clear()
        self.index.previous.clear()
        self.outputs.collect()

    def sync_folds(self):
        d, v = self.doc, self.view
        if not d.markdown_previews:
            return
        folds = {(r.begin(), r.end()) for r in v.folded_regions()}
        visible = {}
        enabled = pref("markdown_preview", True)
        for key, _, start, end in d.model.parts.selected(tuple(d.markdown_previews)):
            source = text(d.model.cells[key]["source"])
            if (
                not enabled
                or source != d.markdown_previews[key]
                or (key == d.active_cell and not v.is_read_only())
            ):
                d.edit_markdown(key)
                continue
            # Fold the trailing newline too, so the preview occupies the
            # footer row without leaving a separate line for the fold marker.
            if (start - 1, end + 1) in folds or v.fold(R(start - 1, end + 1)):
                visible[key] = source
        d.markdown_previews = visible

    def scrolled(self, now):
        if len(self.doc.model.parts) <= WINDOW_THRESHOLD:
            return False
        if self.view.viewport_position() == self.scroll:
            return False
        self.scroll = self.view.viewport_position()
        self.scroll_until = now + 0.14
        region = self.view.visible_region()
        wanted = visible_range(self.doc.model.parts, region.begin(), region.end())
        return wanted.start < self.window.start or wanted.stop > self.window.stop

    def plans(self, rows):
        d = self.doc
        session = d.session
        for key, _, start, end in rows:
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
                tuple(pt - start for pt in d.annotation_ends if start <= pt <= end),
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
        d.annotation_ends = d.border_annotation_ends()
        self.sync_folds()
        layout = self.measure()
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
        parts = d.model.parts
        windowed = len(parts) > WINDOW_THRESHOLD
        region = v.visible_region()
        first = region.begin()
        if windowed:
            self.window = visible_range(parts, first, region.end(), PREFETCH)
            # A structural change can recreate anchors for unchanged cells.
            context += (parts,)
        else:
            self.window = range(len(parts))
        rows = [parts[i] for i in self.window]
        plans, changed, removed = self.index.diff(self.plans(rows), context, windowed)
        anchor = v.text_to_layout(first)[1] if removed else None
        position = v.viewport_position()
        for key in self.markdown_pages.keys() & plans.keys() & self.index.previous.keys():
            if self.index.previous[key].source != plans[key].source:
                del self.markdown_pages[key]
        for key in removed:
            layer = self.cells.pop(key, None)
            if layer:
                layer.dispose()
            self.pending.pop(key, None)
            self.deferred.discard(key)
            self.output_html.pop(key, None)
            if key not in parts.indices:
                self.markdown_pages.pop(key, None)
            self.outputs.forget(key, keep_page=key in parts.indices)
        if removed:
            self.restore_anchor(first, anchor, position)
            self.outputs.collect()
        if not d.motion.until:
            changed.update(self.deferred)
            self.deferred.clear()
        for key in self.index.dirty:
            self.output_html.pop(key, None)
        self.index.commit(plans, context)
        self.gutter = gutter
        # A source edit may shift pending cells even if their plans match.
        for part in rows:
            if part[0] in changed or part[0] in self.pending:
                self.pending[part[0]] = part
        self.drain()
        if v.settings().get("subl_book_command") and getattr(d, "align_pending", False):
            d.align_pending = False
            d.align_cell()

    def drain(self):
        """Keep old layers mounted until their replacements can be drawn."""
        v, d = self.view, self.doc
        parts = d.model.parts
        region = v.visible_region()
        first = region.begin()
        anchor = v.text_to_layout(first)[1]
        x, y = v.viewport_position()
        visible = visible_range(parts, first, region.end())
        painted = set()

        def update(key):
            _, head, start, end = self.pending.pop(key)
            if key not in self.cells:
                self.cells[key] = Decorations(v, key)
            self.paint(self.index.previous[key], head, start, end, self.gutter)
            painted.add(key)

        deadline = monotonic() + BUDGET
        for i in visible:
            key = parts[i][0]
            if key in self.pending:
                update(key)
        if not d.motion.until:
            while self.pending and (not painted or monotonic() < deadline):
                update(next(iter(self.pending)))
        self.last_painted = painted
        if not self.pending:
            self.outputs.collect()
        key, _, _, end = parts[-1]
        if key in self.cells and key not in self.pending:
            self.cells[key].fill_viewport(end + 1)
        if painted:
            self.restore_anchor(first, anchor, (x, y))

    def restore_anchor(self, first, anchor, position):
        x, y = position
        v = self.view
        if y > 0 and not getattr(self.doc, "align_pending", False):
            delta = v.text_to_layout(first)[1] - anchor
            if delta:
                v.set_viewport_position((x, max(0, y + delta)), False)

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
            return cached[1]
        self.outputs.dependencies[key] = set()
        body = self.outputs.render(key, cell["outputs"], self.theme, self.layout)
        self.output_html[key] = (signature, body)
        return body

    def navigate(self, key, href):
        if href.lower().startswith(("https://", "http://")):
            sublime.run_command("open_url", {"url": href})
        elif href.startswith("copy-"):
            self.doc.copy(key, int(href[5:]))
        elif href.startswith(("mdcol-", "mdrow-")):
            action, index, target = href.split("-")
            pages = self.markdown_pages.setdefault(key, {})
            col, row = pages.get(int(index), (0, 0))
            pages[int(index)] = (int(target), row) if action == "mdcol" else (col, int(target))
            self.index.dirty.add(key)
            self.doc.schedule()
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
            render_markdown(
                plan.source,
                layout.columns,
                (
                    layout.preview_content_width,
                    layout.em,
                    self.doc.canvas,
                    self.theme["foreground"],
                ),
                tuple(self.markdown_pages.get(plan.key, {}).items()),
            ),
            layout.columns,
            layout.preview_content_width,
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

        # A preview follows the clipped native fold marker. Its width and
        # left inset already exclude the marker's width.
        inset = g.fold if plan.preview else 0
        origin = g.origin - inset
        stripe_left = g.stripe_left - inset

        def stripe(body):
            if not active:
                return body
            return (
                f'<div style="margin-left:{stripe_left}px;border-left:{g.stripe_width}px solid '
                f'{d.marker_color};padding-left:{g.origin - g.stripe_left - g.stripe_width}px">{body}</div>'
            )

        top = g.top if head == 0 else 0
        canvas_style = f"background-color:{d.canvas};margin-right:-{CANVAS_OVERLAP}px"
        width = g.preview_width if plan.preview else g.total
        if plan.preview:
            # The canvas image only sets a minimum width. Long paragraphs
            # must also leave space for the fold marker and caret, otherwise
            # the entire preview wraps to the next row and loses its inset.
            canvas_style += f";width:{width}px"
        canvas_width = f'<div style="font-size:1px">{rect(width, 1, d.canvas)}</div>'

        def inline(pt, body, click=None):
            panels.append(sublime.Phantom(R(pt), body, sublime.LAYOUT_INLINE, click))

        def panel(pt, body):
            inline(
                pt,
                f'<body style="{canvas_style};padding-top:{top if plan.preview else 0}px">{CSS}{body}{canvas_width}</body>',
                lambda href: self.navigate(key, href),
            )

        stroke = rect(1, g.height, self.edge)
        margin = f"margin:0 {g.margin}px 0 {0 if active else origin}px;"
        spacer = None
        if plan.preview or not cell.get("outputs") or plan.folded:
            self.outputs.dependencies[key] = set()
        if plan.preview:
            preview = (
                f'<div class="cellmd" style="{margin}padding:0 {g.padding + 1}px 0.2rem">'
                f"{self.markdown(plan)}</div>"
            )
            fold = R(head, end + 1)
            footer = STYLE + stripe(preview)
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
        elif not plan.last:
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
            set(d.annotation_ends),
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
