# PowerPlan Importer

Desktop GUI for browsing, importing, activating, inspecting, and managing Windows `.pow` power plans via `powercfg`, built with Python and `pywebview`.

## Features
- **`.pow` Library Browser**: Scans `Power Plans\` (396 plans) with search, category filters (`Recommended`, `Intel`, `Performance`, `Balanced / Idle`, `AMD`), and hardware-aware compatibility badges.
- **One-Click Import & Activate**: Runs `powercfg -import` and optionally `powercfg -setactive <GUID>` in one click.
- **Windows Power Plans Manager**: Lists all installed schemes (`powercfg -list`), highlights the active plan, detects duplicate imports, offers **Clean Duplicates**, **Inspect** (`powercfg -query`), **Export** (`powercfg -export`), **Delete**, and **Restore Ultimate Performance**.
- **Active Plan Sidebar & Quick Reset**: Shows the currently active scheme and GUID with a one-click **Reset to Balanced** button.
- **Activity Log**: Collapsible drawer showing every `powercfg` command executed and its output.

## Launch
- Double-click `run.bat`, or run:
  ```powershell
  python app.py
  ```
