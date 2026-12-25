"""Optional Sublime LSP integration for SublBook's Python cells."""

import sublime
from .core.notebook import python_source
from .core.runtime import BOOKS, PY

try:
    from LSP.plugin import LspPlugin
except ImportError:
    LspPlugin = None


def projection(uri):
    for window in sublime.windows():
        for view in window.views():
            if view.settings().get("subl_book") and view.settings().get("lsp_uri") == uri:
                body = view.substr(sublime.Region(0, view.size()))
                spans = [
                    (r.begin(), r.end()) for r in view.get_regions("subl_book.python")
                ]
                return python_source(body, spans)
    return ""


if LspPlugin:

    class SublBookPython(LspPlugin):
        def __init__(self, session):
            super().__init__(session)
            self.notebooks = {}

        def restore_uris(self, value):
            # Pyrefly normalizes virtual document locations to file: URIs.
            # Only redirect locations belonging to an open notebook.
            if isinstance(value, list):
                for child in value:
                    self.restore_uris(child)
            elif isinstance(value, dict):
                for key, child in list(value.items()):
                    if key in ("uri", "targetUri") and isinstance(child, str):
                        value[key] = self.notebooks.get(child, child)
                    elif key == "changes" and isinstance(child, dict):
                        value[key] = {
                            self.notebooks.get(k, k): v for k, v in child.items()
                        }
                    elif isinstance(child, (list, dict)):
                        self.restore_uris(child)

        def on_server_notification_async(self, notification):
            if notification["method"] == "textDocument/publishDiagnostics":
                self.restore_uris(notification["params"])

        def on_server_response_async(self, response):
            if response["method"] not in (
                "textDocument/completion",
                "textDocument/semanticTokens/full",
            ):
                self.restore_uris(response["result"])

        @classmethod
        def on_pre_start_async(cls, context):
            config = sublime.load_settings("LanguageServers.sublime-settings").get(
                "pyrefly", {}
            )
            if config.get("command"):
                context.configuration.command = list(config["command"])

            settings = context.configuration.settings
            if not settings.get("python.pythonPath"):
                book = BOOKS.get(context.view.id())
                choice = book.session.choice if book else None
                interpreter = (choice or {}).get("exe") or (str(PY) if PY.is_file() else None)
                if interpreter:
                    settings.set("python.pythonPath", interpreter)

        def on_pre_send_notification_async(self, notification):
            method = notification["method"]
            if method == "textDocument/didOpen":
                doc = notification["params"]["textDocument"]
                uri = doc["uri"]
                self.notebooks[uri.replace("sublbook:", "file:", 1)] = uri
                doc["languageId"] = "python"
                doc["text"] = projection(uri)
            elif method == "textDocument/didClose":
                uri = notification["params"]["textDocument"]["uri"]
                self.notebooks.pop(uri.replace("sublbook:", "file:", 1), None)
            elif method == "textDocument/didChange":
                params = notification["params"]
                uri = params["textDocument"]["uri"]
                # An edit can change which rows belong to code. Send one complete
                # projection rather than applying raw edits to masked Markdown.
                params["contentChanges"] = [{"text": projection(uri)}]


def plugin_loaded():
    if LspPlugin:
        SublBookPython.register()


def plugin_unloaded():
    if LspPlugin:
        SublBookPython.unregister()
