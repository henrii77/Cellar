# SublBook — Jupyter Notebooks for Sublime Text

Edit and run Jupyter notebooks directly in Sublime Text, with local Python kernels, inline plots, DataFrame tables, Markdown previews and code intelligence.

![Bike Share notebook in SublBook with a rendered Markdown table and equation, Python cells, a pandas DataFrame and a Matplotlib chart comparing weekday and weekend rides](docs/images/bike-share-preview.png)

## Installation

SublBook has been tested on macOS with Sublime Text 4 build 4215 and its Python 3.14 plugin host. Install Python 3 on your PATH and either `uv` or Python 3.10+ with `pip` and `venv`.

**Install with Package Control**

1. Open the Command Palette (`⌘⇧P` on macOS) and choose **Package Control: Install Package**. If Package Control is missing, choose **Tools → Install Package Control** first.
2. Search for **SublBook** and select it. If it isn't listed yet, run **Package Control: Add Repository**, enter `https://github.com/henrii77/SublBook`, then repeat **Install Package**.
3. Open an `.ipynb` file or choose **SublBook: New Notebook**. To try the included example, open **Preferences → Browse Packages** and select [SublBook Demo.ipynb](examples/SublBook%20Demo.ipynb) in `SublBook/examples`.
4. Choose **Set Up** when prompted. SublBook downloads Jupyter, pandas, Matplotlib and its other dependencies into a private environment. Your project environments stay unchanged.

Saved outputs appear when you open a notebook. To run the code yourself, [choose a kernel](#kernel).

## Commands

Open **Tools → Command Palette** (`⌘⇧P` on macOS) and type `SublBook`. Notebook commands start with `SublBook:` and preferences start with `Preferences: SublBook`. Open a notebook to see the cell and kernel commands.

| Command | What it does |
| --- | --- |
| Preferences: SublBook Settings | Edit SublBook preferences alongside the defaults. |
| Preferences: SublBook Key Bindings | View SublBook shortcuts alongside your own key bindings. |
| New Notebook | Create a blank notebook. |
| Rebuild View | Redraw the notebook while keeping the kernel running. |
| Open Notebook… | Choose an existing notebook. |
| Recover Draft… | Reopen an unsaved draft stored on this computer. |
| Save Notebook | Save cells, outputs and metadata to the notebook file. |
| Save Notebook As… | Save the notebook under a new name or location. |
| Run Cell | Run the selected code cell or preview Markdown in Jupyter mode. |
| Run Cell and Advance | Run the cell and select the next one, adding a cell at the end if needed. |
| Run Cell and Insert Below | Run the cell and insert a code cell below it. |
| Run All | Run all code cells in notebook order. |
| Previous Cell | Select the cell above. |
| Next Cell | Select the cell below. |
| Insert Code Above | Add a code cell above the selection. |
| Insert Code Below | Add a code cell below the selection. |
| Insert Markdown Below | Add a Markdown cell below the selection. |
| Move Cell Up | Move the selected cell up one position. |
| Move Cell Down | Move the selected cell down one position. |
| Delete Cell | Remove the selected cell and its outputs. |
| Toggle Output | Hide or show the selected cell’s output. |
| Clear Output | Remove the selected cell’s output and execution count. |
| Select Python Kernel | Choose the Python interpreter for this notebook. |
| Interrupt Kernel | Ask the kernel to stop the current execution. |
| Restart Kernel | Start a fresh session with no live variables. |
| Shut Down Kernel | Stop the notebook’s kernel. |
| Restart Helper | Restart SublBook’s background process if it stops responding. |
| Use Jupyter Keys | Switch to the default notebook shortcuts. |
| Use Vintage Keys | Switch to shortcuts for Vintage command mode. |

## Keybinds

SublBook opens in **navigation mode** with the default Jupyter keys. A vertical stripe on the left marks the selected cell. Press `Enter` to edit its text and `Esc` to return to navigation.

The tables use macOS key names. `Option` is `Alt`. Press keys joined by `+` together and keys separated by spaces in sequence.

| Action | Shortcut | Mode |
| --- | --- | --- |
| Edit selected cell | `Enter` | Navigation |
| Return to navigation | `Esc` | Editing |
| Select previous / next cell | `↑` / `↓` or `K` / `J` | Navigation |
| Jump to previous / next cell | `Ctrl+Option+↑` / `Ctrl+Option+↓` | Either |
| Run in place | `Cmd+Enter` (macOS) or `Ctrl+Enter` | Either |
| Run and advance | `Shift+Enter` | Either |
| Run and insert below | `Option+Enter` | Either |
| Run all | `Shift+Option+Enter` | Either |
| Insert code above / below | `A` / `B` | Navigation |
| Insert Markdown below | `M` | Navigation |
| Move cell up / down | `Option+↑` / `Option+↓` | Navigation |
| Delete cell without confirmation | `X` or `D D` | Navigation |
| Toggle output | `O` | Navigation |
| Interrupt / restart kernel | `I I` / `0 0` | Navigation |
| Undo / redo cell changes | `⌘Z` / `⌘⇧Z` or `Ctrl+Z` / `Ctrl+Shift+Z` | Navigation |
| Save / save as | `⌘S` / `⌘⇧S` | Either |
| Show Python hover info | `Ctrl+Option+H` | Either, with LSP |
| Show Python hover info | `Shift+K` | Navigation, with LSP |
| Go to definition / find references | `F12` / `Shift+F12` | Either, with LSP |

<details>
<summary>Vintage shortcuts</summary>

Choose **SublBook: Use Vintage Keys** and enter Vintage command mode. To switch back, choose **SublBook: Use Jupyter Keys**.

| Action | Shortcut |
| --- | --- |
| Previous / next cell | `[ c` / `] c` |
| Insert code above / below | `Space n a` / `Space n b` |
| Insert Markdown below | `Space n m` |
| Move cell up / down | `Space n Shift+K` / `Space n j` |
| Delete cell | `Space n d` |
| Run all | `Space n r` |
| Select Python kernel | `Space n k` |
| Interrupt kernel | `Space n i` |
| Restart kernel | `Space n Shift+R` |
| Shut down kernel | `Space n s` |
| Toggle / clear output | `Space n o` / `Space n c` |

</details>

## Language support

SublBook currently runs **Python only**. In Jupyter mode, press `Ctrl+Enter` on a Markdown cell to preview it or `Enter` to edit the source. Markdown previews use `mdpopups` from Package Control. SublBook renders math with Matplotlib without starting a kernel.

Markdown previews wrap long web addresses while preserving the link destination. Pipe tables with a header and separator row use the same grid as DataFrame outputs. Use the arrows above a table to page through columns or move between groups of 25 rows. Editing the cell reveals the original Markdown.

For Python hover information, definitions and references, install Sublime’s **LSP** package and make `pyrefly lsp` available on your PATH. You can also set `command` in `Packages/User/SublBook.sublime-settings` to point to your Pyrefly executable. Pyrefly analyzes code cells in notebook order. When the language server starts, SublBook passes the selected Python interpreter or falls back to its bundled Python if installed. An explicit `settings.python.pythonPath` in SublBook’s LSP configuration takes precedence. If you switch kernels, restart the SublBook language server to pick up the change.

## Kernel

Each notebook has its own local Python session. Only run notebooks and interpreters you trust. Code runs with your usual file and network permissions.

**Use SublBook’s bundled Python**

1. Open a notebook and choose **SublBook: Select Python Kernel** from the Command Palette.
2. Select **SublBook • bundled Python**. It includes pandas and Matplotlib.
3. Press `Ctrl+Enter` to run a cell or choose **SublBook: Run All** to run the demo. The kernel starts on the first run.

**Use your project’s Python**

Activate your project’s virtual environment and install `ipykernel` in it.

```sh
python -m pip install ipykernel
```

Choose **SublBook: Select Python Kernel** and pick the project interpreter. If it isn’t listed, browse to its executable, such as `.venv/bin/python` on macOS. Install any packages your notebook imports in that same environment.

Cells share variables until you restart, switch or shut down the kernel. Closing the notebook also stops the session. Saved outputs and execution counts can remain visible after a restart, so rerun earlier cells to recreate their variables.

## Notebook layout

Use **Preferences: SublBook Settings** to adjust the layout. The defaults leave 24 px above the first cell (`notebook_top_padding`), 24 px on each side (`cell_margin`) and 16 px inside cells (`cell_padding`). Set `active_cell_indicator` to `"none"` to hide the stripe. Use `cell_border` and `markdown_preview` to toggle borders and rendered Markdown independently.

**SublBook: Rebuild View** recreates decorations while keeping the kernel running. Closing the notebook or reloading the plugin ends the session.

## Development

For development, use a Git checkout in place of the Package Control installation. If you installed SublBook through Package Control, remove it with **Package Control: Remove Package** first. Open **Preferences → Browse Packages** and clone the repository there as `SublBook`. On macOS, run the following in Terminal.

```sh
cd "$HOME/Library/Application Support/Sublime Text/Packages"
git clone https://github.com/henrii77/SublBook.git SublBook
```

Open a notebook and choose **Set Up** if prompted. Save open notebooks before reloading the plugin. To check a UI change, restart Sublime Text, reopen the demo and try running, editing and saving a copy.

| Files | Responsibility |
| --- | --- |
| [sublbook.py](sublbook.py) | Sublime command registration and dispatch. |
| [core](core/) | Notebook data, cell identities, persistence and runtime settings. |
| [editor](editor/) | Notebook lifecycle, buffer projection, selection and Sublime events. |
| [rendering](rendering/) | Cell layout, themes, Markdown previews, text wrapping, tables and output rendering. |
| [kernel](kernel/) | Session state, environment selection and worker communication. |
| [backend/worker.py](backend/worker.py) | Kernel discovery, execution and notebook file handling. |
| [backend/setup_env.py](backend/setup_env.py) and [requirements.txt](backend/requirements.txt) | Private environment setup and dependencies. |
| [notebook_minimap.py](notebook_minimap.py) | Minimap visibility for notebook windows. |
| [notebook_lsp.py](notebook_lsp.py) | Pyrefly integration. |
| [Default.sublime-commands](Default.sublime-commands) and [Default.sublime-keymap](Default.sublime-keymap) | Command Palette entries and keyboard shortcuts. |

### Rendering and resize behavior

SublBook checks the viewport every 64 ms at rest and targets 16 ms between checks during a resize. Sublime controls actual scheduling. During a drag the renderer prioritizes visible cells and two neighbors on each side. Short rows use temporary right-edge annotations. Existing rich outputs retain their previous dimensions until the viewport has been stable for 140 ms. The renderer then restores precise edges and refreshes offscreen cells in small batches with a 6 ms target. A single expensive cell can exceed this budget.

Notebooks above 64 cells plan decorations for the visible region and eight neighbours on each side. When the viewport approaches the edge of this window, SublBook removes distant decorations and adjusts the viewport to keep the first visible text in place. New rich outputs reserve estimated space while loading. Image heights are cached on revisits. The scrollbar can change as actual heights become known. Only four preview requests can be in flight at once. Stream previews use a local prefix while copying and saving retain the full output.

A single edit inside a cell updates its source and shifts positions in blocks of 128 cells. Multi-range edits, boundary changes, mini-diff mode, execution and saving use full validation. Timed recovery writes run in the background. Closing a notebook finishes its recovery synchronously.

### Measuring performance

- [tools/benchmark.py](tools/benchmark.py) times nine simulated width changes in a 200-cell scratch notebook and checks the final geometry of mounted cells.
- [tools/scale.py](tools/scale.py) runs in the Sublime console with the [comparison package](tools/compare.py) installed. It times 21 inserts and direct redraws per size from 10 through 10,000 cells. It checks source, Unicode edits, undo, redo and position consistency. Both editor benchmarks briefly block Sublime. They exclude deferred work and screen presentation.
- Run `"$PYTHON" tools/scale_io.py` with the interpreter below to check 100 MB saves, reloads and recovery snapshots in temporary directories. This exercises the file and model code outside Sublime, excluding transport and view setup.

### Running tests

After **Set Up** finishes, run the unit and integration tests from the repository root. On macOS, use the Python interpreter SublBook installed alongside the Packages directory.

```sh
PYTHON="$HOME/Library/Application Support/Sublime Text/SublBook/environment/bin/python"
"$PYTHON" -m unittest discover -s tests
"$PYTHON" tests/integration.py
```

The integration test starts local kernels and uses a temporary directory to check execution, interruption, restart, rich output, saving and file conflicts.

## License

[MIT](LICENSE)
