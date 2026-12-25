import sublime
import sublime_plugin


# Sublime stores minimap visibility per window, so remember each window separately.
_previous = {}


def sync(window):
    if not window or not window.is_valid():
        return
    view = window.active_view()
    if view and view.settings().get("subl_book"):
        _previous.setdefault(window.id(), window.is_minimap_visible())
        if window.is_minimap_visible():
            window.set_minimap_visible(False)
    elif window.id() in _previous:
        window.set_minimap_visible(_previous.pop(window.id()))


def plugin_loaded():
    for window in sublime.windows():
        sync(window)


def plugin_unloaded():
    for window in sublime.windows():
        if window.id() in _previous:
            window.set_minimap_visible(_previous.pop(window.id()))


class SublBookMinimapEvents(sublime_plugin.EventListener):
    def on_activated(self, view):
        # New scratch views receive the notebook flag after activation.
        sublime.set_timeout(lambda: sync(view.window()) if view.is_valid() else None)

    def on_pre_close(self, view):
        window = view.window()
        if window and window.id() in _previous:
            sublime.set_timeout(lambda: sync(window))

    def on_pre_close_window(self, window):
        if window.id() in _previous:
            window.set_minimap_visible(_previous.pop(window.id()))
