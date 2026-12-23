# Cellar for Sublime Text

Edit and run Jupyter notebooks in Sublime Text. Cellar supports local Python kernels, inline plots, DataFrame tables, Markdown previews and optional Pyrefly language support.

## Installation

Cellar was tested on macOS with Sublime Text 4 build 4215 and its Python 3.14 plugin host. Install Python 3 on PATH and either uv or Python 3.10+ with pip and venv.

For a fresh install, open **Preferences → Browse Packages** and clone the repository into that directory. On macOS you can run the following from Terminal.

```sh
cd "$HOME/Library/Application Support/Sublime Text/Packages"
git clone https://github.com/henrii77/Cellar.git Cellar
```

Keep the package folder named `Cellar`. On first use, approve Set Up to download dependencies. The plugin stores the helper environment, logs and recovery drafts in the Cellar directory beside Packages. It generates a local notebook color scheme inside the package using the current theme.

## Try it

Open [Cellar Demo.ipynb](examples/Cellar%20Demo.ipynb) with File → Open. Saved outputs display immediately. Choose **Cellar: Run All** in the Command Palette and select **Cellar • bundled Python** when prompted to regenerate the table and chart. The kernel starts on demand. Only run code and interpreters you trust. The private environment isolates dependencies, but executed code has your usual file and network access.

## Editing and saving

Use the Command Palette and search for **Cellar** to create, open or recover a notebook. Blank .ipynb files open with one empty Python cell. The file stays untouched until you save. Notebook tabs hide line numbers and the minimap. Switching to a regular tab restores the window’s previous minimap setting. A blue bar follows the active cell. A notebook uses one continuous scratch buffer with Python highlighting. The blank spacers contain hidden cell headers. Keep these rows intact when selecting or copying across cells. Use the shortcuts or Command Palette to insert, move or delete cells. If a header breaks, use Undo before running or saving. Existing Markdown opens rendered. Navigate to its cell and press Enter or choose **Cellar: Edit Markdown Source** to edit. Ctrl+Enter renders it in place and Shift+Enter renders it and advances. Sublime folds the source, so a small fold marker may remain. Rendering does not require a kernel. Undo covers source edits and structural changes. It cannot undo executed code or restore kernel variables.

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

Tables are static images generated from the HTML representation. Table previews scale up to fit the available editor width. A DataFrame that pandas already shortened may contain ellipses. Previews show up to 15 rows including the header, 32 columns subject to width, two lines per field and the first 40 outputs. PNG and JPEG plots display inline. Other formats fall back to text where available. Preview limits do not trim the saved output. Interactive widgets, JavaScript, input prompts and remote kernels are outside this version.

Code cells use a full-width darker background with a blue bar beside the active cell. Subtle dividers mark the top and bottom of each code cell, with its outputs grouped underneath and aligned with the code text.

## Testing

Run tests/integration.py with the private environment's Python to exercise local kernels, interrupt, restart, failure recovery, rich output, copying, saving and conflict handling in a temporary directory.
