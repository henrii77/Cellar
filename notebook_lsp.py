"""Optional Sublime LSP integration for Cellar's Python cells."""

import sublime
from .model import HEADER, PAD

try:
    from LSP.plugin import LspPlugin
except ImportError:
    LspPlugin = None


def python_source(body):
    # Keep every row and every Python column in place for LSP positions.
    lines = body.split("\n")
    code = False
    for i, line in enumerate(lines):
        match = HEADER.fullmatch(line)
        if match:
            code = match[1] == "code"
        if match or not code or line == PAD:
            lines[i] = ""
    return "\n".join(lines)


if LspPlugin:

    class CellarPython(LspPlugin):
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
                        value[key] = {self.notebooks.get(k, k): v for k, v in child.items()}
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
            config = sublime.load_settings("LanguageServers.sublime-settings").get("pyrefly", {})
            if config.get("command"):
                context.configuration.command = list(config["command"])

        def on_pre_send_notification_async(self, notification):
            method = notification["method"]
            if method == "textDocument/didOpen":
                doc = notification["params"]["textDocument"]
                uri = doc["uri"]
                self.notebooks[uri.replace("cellar:", "file:", 1)] = uri
                doc["languageId"] = "python"
                doc["text"] = python_source(doc["text"])
            elif method == "textDocument/didClose":
                uri = notification["params"]["textDocument"]["uri"]
                self.notebooks.pop(uri.replace("cellar:", "file:", 1), None)
            elif method == "textDocument/didChange":
                params = notification["params"]
                uri = params["textDocument"]["uri"]
                # An edit can change which rows belong to code. Send one complete
                # projection rather than applying raw edits to masked Markdown.
                for window in sublime.windows():
                    for view in window.views():
                        if view.settings().get("cellar") and view.settings().get("lsp_uri") == uri:
                            body = view.substr(sublime.Region(0, view.size()))
                            params["contentChanges"] = [{"text": python_source(body)}]
                            return
                params["contentChanges"] = []


def plugin_loaded():
    if LspPlugin:
        CellarPython.register()


def plugin_unloaded():
    if LspPlugin:
        CellarPython.unregister()
