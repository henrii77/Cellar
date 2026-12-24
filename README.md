# Cellar for Sublime Text

Edit and run Jupyter notebooks in Sublime Text. Cellar supports local Python kernels, inline plots, DataFrame tables, syntax-highlighted Markdown and optional Pyrefly language support.

![Cellar in Sublime Text showing Python cells and a pandas DataFrame](docs/images/cellar-notebook.png)

## Installation

Cellar was tested on macOS with Sublime Text 4 build 4215 and its Python 3.14 plugin host. Install Python 3 on PATH and either uv or Python 3.10+ with pip and venv.

For a fresh install, open **Preferences → Browse Packages** and clone the repository into that directory. On macOS you can run the following from Terminal.

```sh
cd "$HOME/Library/Application Support/Sublime Text/Packages"
git clone https://github.com/henrii77/Cellar.git Cellar
```

Keep the package folder named `Cellar`. On first use, approve Set Up to download dependencies. The plugin stores the helper environment, logs and recovery drafts in the Cellar directory beside Packages. Notebook cells, output panels, tables, and the active-cell marker follow Sublime’s selected color scheme, including automatic light and dark switching. Set `"notebook_gutter": true` in Cellar settings and reopen the notebook to use a native gutter stripe instead of the footer dot. Cellar generates hidden edit and navigation variants inside the package and leaves your original scheme and preferences untouched.

## Try it

Open [Cellar Demo.ipynb](examples/Cellar%20Demo.ipynb) with File → Open. Saved outputs display immediately. Choose **Cellar: Run All** in the Command Palette and select **Cellar • bundled Python** when prompted to regenerate the table and chart. The kernel starts on demand. Only run code and interpreters you trust. The private environment isolates dependencies, but executed code has your usual file and network access.

## Editing and saving

Use the Command Palette and search for **Cellar** to create, open or recover a notebook. Blank .ipynb files open with one empty Python cell. The file stays untouched until you save. Notebook tabs hide line numbers and the minimap. Switching to a regular tab restores the window’s previous minimap setting. In navigation mode, a dot at the lower right marks the active cell. Code cells use thin horizontal borders, inset text and a color-coded execution status at the lower left. Outputs align with the code. The visual inset does not add whitespace to the notebook. `[ ]` means no recorded run, `[…]` queued, `[*]` running, `[3] ✓` completed on run 3 and `[3] ✕` failed on run 3. A dash means the count is unavailable. Saved counts can come from an earlier kernel session. A notebook uses one continuous scratch buffer with Python highlighting. Sublime tracks cells as named regions. There are no generated `# %%` headers. Each top spacer has one nonprinting character for syntax highlighting. Normal cross-cell copy skips the spacers. Use the shortcuts or Command Palette to insert, move or delete cells. If an editor command damages a boundary, undo it before running or saving. Markdown opens as editable source. In Jupyter mode, Run Cell previews the selected Markdown cell in place with minihtml. Shift+Enter previews and advances. Enter restores the source for editing. Esc alone leaves the source visible. Previews are temporary and use the mdpopups library from Package Control. Raw HTML is escaped and images show their alt text.

Use `$x^2$` for inline math or `$$\frac{a}{b}$$` for a centered equation. Cellar renders transparent images with Matplotlib MathText in the bundled helper. No notebook imports, running kernel or TeX installation are needed. Unsupported LaTeX stays visible as source. Use backticks or escaped dollar signs for literal math delimiters. In Jupyter mode, press Enter to edit, Esc to navigate or Shift+Enter to advance. Only Python cells run in the kernel. Undo covers source edits and structural changes. It cannot undo executed code or restore kernel variables.

Press **⌘S** to save or **⌘⇧S** to save a copy. The dot in the tab name indicates changes. The plugin writes Jupyter format 4 JSON, including outputs, execution counts, cell metadata and attachments. It checks for external file changes before replacing a file. If a conflict occurs, save a copy. **Cellar: Recover Draft…** lists closed unsaved drafts. Drafts are stored locally and may contain outputs and sensitive data. Save before updating or reloading the plugin. If Sublime restores a disconnected scratch tab, open the original file or use Recover Draft before editing.

## Python language support

With Sublime LSP installed, Cellar uses your configured Pyrefly command or falls back to `pyrefly lsp` on PATH. The server analyzes Python cells in notebook order, independently of kernel execution. Markdown, raw cells and outputs are excluded. The virtual Python document is kept in memory. Python imports use Pyrefly’s project environment, which may differ from the selected kernel. Whole-document formatting is disabled to protect cell boundaries.

## Shortcuts

| Action | Shortcut |
| --- | --- |
| Python hover | Ctrl+Option+H, or Shift+K in navigation |
| Definition / references | F12 / Shift+F12 |
| Run and advance | Shift+Enter |
| Run in place | Ctrl+Enter |
| Run and add a cell | Option+Enter |
| Select a cell | Esc, then ↑ or ↓ (or K / J) |
| Edit the selected cell | Enter |
| Jump between cells while editing | Ctrl+Option+↑ / ↓ |
| Insert code above / below | A / B in navigation |
| Insert Markdown below | M in navigation |
| Move selected cell | Option+↑ / ↓ in navigation |
| Delete cell | x or d twice in navigation, without confirmation |
| Toggle output | O in navigation |
| Run all | Shift+Option+Enter |
| Interrupt / restart | I twice / 0 twice in navigation |

Cellar opens in cell navigation. Press Enter to type normally and Esc to return to navigation. Select **Cellar: Select Python Kernel** from the Command Palette to choose an interpreter. **Cellar: Use Vintage Keys** enables the optional Vintage preset with Space n k for kernel selection, Space n r for Run All, and [c or ]c to move between cells. **Cellar: Use Jupyter Keys** restores the default. Other keymaps can override these shortcuts. All notebook actions are available from the palette. Set `"open_ipynb": false` in Packages/User/Cellar.sublime-settings to disable automatic opening.

## Kernels and outputs

Each notebook has its own local session. Select a Python interpreter with ipykernel installed, or use the bundled Python with pandas and Matplotlib. The picker checks nearby virtual environments, common uv and conda locations, registered Python kernels and system interpreters. You can browse for an executable. Changing kernels or restarting clears live variables. Closing the tab stops the session. Use **Cellar: Restart Helper** if the worker stops responding.

Cellar draws standard DataFrames with native minihtml text, alternating row shading and right-aligned numeric columns. Use ◀ and ▶ above wide tables to page through columns independently. An unlabeled index stays visible when space permits. Complex tables fall back to paginated PNG previews. Inline previews do not support text selection. A DataFrame that pandas already shortened may contain ellipses. Previews show up to 15 rows including the header, 32 columns per page subject to width, two lines per field and the first 40 outputs. PNG and JPEG plots display inline. Other formats fall back to text where available. Preview limits do not trim the saved output. Interactive widgets, JavaScript, input prompts and remote kernels are outside this version.

Code cells use a full-width darker background with a blue bar beside the active cell. Subtle dividers mark the top and bottom of each code cell, with its outputs grouped underneath and aligned with the code text.

## Testing

Run tests/integration.py with the private environment's Python to exercise local kernels, interrupt, restart, failure recovery, rich output, copying, saving and conflict handling in a temporary directory.
