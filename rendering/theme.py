"""Derive the two view-local schemes from the user's theme."""

import hashlib
import json
import os

import sublime

from ..core.runtime import BOOKS, ROOT
from .notebook_colors import blend, legacy_layers, palette


def scheme_key(view):
    prefs = sublime.load_settings("Preferences.sublime-settings")
    mode = sublime.ui_info().get("system", {}).get("style", "dark")
    return (
        prefs.get("color_scheme"),
        mode,
        view.settings().get(mode + "_color_scheme"),
    )


def refresh_scheme(doc):
    view = doc.view
    settings = view.settings()
    doc.scheme_key = scheme_key(view)
    # Remove only our override to read the inherited scheme, including project settings.
    if settings.get("color_scheme", "").startswith(f"Packages/{ROOT.name}/"):
        settings.erase("color_scheme")
    name = settings.get("color_scheme", "")
    if name == "auto":
        name = doc.scheme_key[2] or ""
    style = view.style()
    doc.source_bg = doc.canvas = style["background"]
    doc.marker_color = style["foreground"]
    doc.scheme_files = ()
    doc.renderer.outputs.table_images.clear()
    try:
        source, canvas, stripe = palette(style)
        scheme = code_scheme(name, source, canvas, stripe)
        if scheme:
            doc.scheme_files = write_schemes(scheme, name)
            doc.source_bg, doc.canvas = source, canvas
            doc.marker_color = stripe
            apply_scheme(view)
            # New resources may take a moment to enter Sublime's package index.
            if settings.get("color_scheme") not in doc.scheme_files:
                original = settings.get("color_scheme")

                def ready():
                    if view.is_valid() and settings.get("color_scheme") == original:
                        apply_scheme(view)
                        doc.schedule()

                sublime.set_timeout(ready, 350)
    except Exception as e:
        print("SublBook theme:", e)


def code_scheme(name, source, bg, stripe):
    scheme = dict(name="SublBook Notebook", variables={}, globals={}, rules=[])
    if name.endswith(".tmTheme"):
        path = name if "/" in name else sublime.find_resources(name)[-1]
        layers = legacy_layers(sublime.load_binary_resource(path))
        scheme["globals"].update(layers[0]["settings"])
        for layer in layers[1:]:
            if layer.get("scope"):
                rule = dict(layer["settings"], scope=layer["scope"])
                if "fontStyle" in rule:
                    rule["font_style"] = rule.pop("fontStyle")
                scheme["rules"].append(rule)
    elif name.endswith(".sublime-color-scheme"):
        resources = sublime.find_resources(os.path.basename(name))
        if not resources:
            return
        for path in resources:
            layer = sublime.decode_value(sublime.load_resource(path))
            for key in ("variables", "globals"):
                scheme[key].update(layer.get(key, {}))
            scheme["rules"].extend(layer.get("rules", []))
    else:
        return
    scheme["globals"].update(
        background=source,
        rulers=bg,
        # Match the output panels and gaps between cells.
        gutter=bg,
        line_highlight=blend(bg, source, 0.45),
        line_diff_added=stripe,
        line_diff_modified=stripe,
        fold_marker=source,
    )
    scheme["rules"].append(dict(scope="region.subl_book.canvas", foreground=bg, background=bg))
    return scheme


def write_schemes(scheme, base):
    # Sublime merges same-named schemes across packages, even when the view
    # selects a full resource path. Isolate each build and project theme.
    identity = f"{ROOT.name}:v2:{base}"
    suffix = hashlib.sha256(identity.encode()).hexdigest()[:12]
    paths = []
    for name in ("SublBookLocal", "SublBookNavigation"):
        if name == "SublBookNavigation":
            scheme["globals"].update(
                line_highlight=scheme["globals"]["gutter"],
                caret="#00000000",
                block_caret="#00000000",
                block_caret_border="#00000000",
            )
        dest = ROOT / f"{name}-{suffix}.hidden-color-scheme"
        paths.append(f"Packages/{ROOT.name}/" + dest.name)
        data = json.dumps(scheme)
        if not dest.exists() or dest.read_text() != data:
            dest.write_text(data)
    return tuple(paths)


def apply_scheme(view):
    if not view.is_valid():
        return
    doc = BOOKS.get(view.id())
    if doc and doc.scheme_files:
        path = doc.scheme_files[bool(view.settings().get("subl_book_command"))]
        if sublime.find_resources(os.path.basename(path)):
            view.settings().set("color_scheme", path)
