"""Compare render inputs without touching Sublime or hashing binary outputs."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CellPlan:
    key: str
    source: str
    kind: str
    active: bool
    preview: bool
    folded: bool
    count: object
    execution: tuple
    annotation_ends: tuple
    last: bool
    output_revision: int


class PlanIndex:
    def __init__(self):
        self.previous = {}
        self.context = None
        self.dirty = set()

    def diff(self, plans, context, windowed=False):
        current = {plan.key: plan for plan in plans}
        removed = self.previous.keys() - current.keys()
        # Structural edits can recreate anchors even for identical source.
        reset = context != self.context or (not windowed and tuple(current) != tuple(self.previous))
        changed = {
            k
            for k, plan in current.items()
            if reset or k in self.dirty or self.previous.get(k) != plan
        }
        return current, changed, removed

    def commit(self, current, context):
        self.previous = current
        self.context = context
        self.dirty.clear()
