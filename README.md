# DSA Atelier

A local, offline-first LeetCode workbench that turns your daily problem notes into one single, continuously updated **16-chapter PDF monograph** (`DSA_Master_Log.pdf`).

No cloud accounts, no database servers, no Node toolchains, and no SaaS subscriptions. You paste a problem's **Question (Markdown)**, **Python Solution**, and **Plain-Text Execution Trace** into three separate windows, choose its DSA chapter, and press **`EXECUTE`**. The app stamps the exact date and time, appends the entry to that chapter's stack, and typesets a fresh copy of your master PDF while keeping every unsolved chapter as a clean, dedicated blank page waiting to be filled.

---

## Visual Overview

### The Workbench — Daylight Paper & Late-Night Lab

| Daylight Paper (Default) | Late-Night Lab |
| :---: | :---: |
| ![Daylight Atelier Workbench](docs/assets/portal_daylight.png) | ![Late-Night Lab Workbench](docs/assets/portal_obsidian.png) |

### The Single Master PDF — *The Algorithmic Monograph*

| Page 1 · Cover & Clickable TOC | Solved Chapter · Math, Code & Trace | Unsolved Chapter · Dedicated Blank Page |
| :---: | :---: | :---: |
| ![Monograph Cover](docs/assets/pdf_cover.png) | ![Solved Chapter Page](docs/assets/pdf_solved_ch04_p1.png) | ![Blank Chapter Page](docs/assets/pdf_blank_ch02.png) |

---

## How It Works

```text
  [ Three-Window Web Workbench (127.0.0.1:8765) ]
      01 Question (Markdown + LaTeX)
      02 Python 3 Answer
      03 Execution Workflow (Plain-Text Dry Run)
                         │
                         │  Press EXECUTE (Ctrl+Enter)
                         ▼
       [ Local Python Server (app/server.py) ]
         • Stamps exact local date & time
         • Writes data/dsa_logs.json atomically
         • Saves rolling backup in data/backups/ (last 30)
                         │
                         ▼
    [ Monograph Typesetter (app/pdf_generator.py) ]
      • Repairs unclosed Markdown code fences
      • Renders inline/display LaTeX offline (app/math_renderer.py)
      • Highlights Python with a print-tuned Editorial Ink theme (Pygments)
      • Prints A4 HTML to PDF via local headless Chrome / Chromium / Edge
                         │
                         ▼
               [ DSA_Master_Log.pdf ]
      Page 1: Cover, telemetry ledger, 16-chapter bar, clickable TOC
      Chapters 01–16: Solved entries stacked chronologically, or 1 blank page
```

### Why JSON → Regenerated Single PDF?

Patching binary PDF pages in place breaks pagination and Table of Contents links. Instead, `data/dsa_logs.json` acts as the single human-readable source of truth. Every time you press **`EXECUTE`** (or edit/delete an entry), the entire PDF is atomically recompiled in ~0.5–1.5 seconds via a temp file + `os.replace`. Previously logged problems across all 16 chapters remain intact, chapter counts stay synchronized, and the master file is never left half-written.

---

## What Is Built In

- **Three Dedicated Copy-Paste Windows**:
  - **01 · Question (`Markdown`)** — Write/Preview toggle (server-rendered to match the PDF), auto-extracts Problem Title from `# ...` and Difficulty from `**Difficulty:** ...`, offline LaTeX math (`$O(n^2)$`, `$1 \le n \le 10^5$`, `$i^{th}$`, `\frac{a}{b}`), and automatic repair of unclosed triple-backtick fences.
  - **02 · Python Answer (`Python 3`)** — Synchronized line-number gutter, `Tab` / `Shift+Tab` 4-space indentation, and smart newline auto-indent.
  - **03 · Execution Workflow (`Plain Text`)** — Full-width monospace canvas built for large ASCII dry runs (50,000+ characters), with a live `chars · lines · max col / 88` ruler so diagrams align cleanly inside A4 margins without mid-line wrapping, plus a fullscreen expand mode and `2+1` / `3-Col` layout switch.
- **16 Canonical DSA Chapters** (plus custom chapter creation):
  `01 Arrays & Hashing`, `02 Two Pointers`, `03 Sliding Window`, `04 Stack & Monotonic Stack`, `05 Binary Search`, `06 Linked List`, `07 Trees & BST`, `08 Tries`, `09 Heap / Priority Queue`, `10 Backtracking`, `11 Graphs (BFS / DFS)`, `12 Advanced Graphs`, `13 Dynamic Programming`, `14 Greedy`, `15 Intervals`, `16 Bit Manipulation & Math`.
- **Single Blank Page per Unsolved Chapter**: Every chapter with zero logged problems occupies exactly one clean white page framed with minimal architectural corner registration marks.
- **Built-In Retention & Focus Mechanics**:
  - **16-Chapter Mastery Strip** in the top bar (hollow when open, solid vermilion when unlocked).
  - **12-Week Daily Execution Heatmap** and consecutive-day streak counter.
  - **Quiet Flow Stopwatch** that starts automatically on your first keystroke and records solve time alongside the exact execution timestamp.
  - **Active Recall (`Revisit`)** modal that opens any logged problem with its **Key Insight**, **Python Solution**, and **Execution Workflow** hidden behind click-to-reveal shutters.
  - **Auto-Draft Protection** via `localStorage` so closing a tab mid-trace never discards unsaved work.

---

## Dependencies

DSA Atelier uses Python's standard library for its HTTP server, storage, and PDF page counter. It only requires two small Python packages and any local Chromium-based browser for headless PDF printing:

| Dependency | Purpose | Requirement |
| :--- | :--- | :--- |
| **Python** | Runs the local server, math renderer, and storage layer | Python 3.10+ (tested on 3.12) |
| **`markdown`** | Converts Question Markdown to HTML | `>= 3.5` (in `requirements.txt`) |
| **`pygments`** | Syntax-highlights Python 3 solutions for the PDF | `>= 2.17` (in `requirements.txt`) |
| **Chromium-based browser** | Headless HTML-to-PDF rendering (`--headless=new --print-to-pdf`) | **Linux:** Google Chrome or Chromium<br>**Windows:** Google Chrome or Microsoft Edge (pre-installed on Windows 10/11) |

Zero external CDNs are loaded at runtime; fonts fall back gracefully to local system editorial typefaces (`P052` / `Noto Serif` / `Palatino Linotype`, `Noto Sans` / `Segoe UI`, `DejaVu Sans Mono` / `Cascadia Mono` / `Consolas`).

---

## Installation & Usage

### Linux (Ubuntu / Debian / Arch / Fedora)

**1. Clone the repository**
```bash
git clone https://github.com/SreeHz/dsa-atelier.git
cd dsa-atelier
```

**2. Install Python dependencies**

Using a virtual environment (recommended — `start_dsa_logger.sh` automatically detects `.venv`):
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Or on Debian/Ubuntu using system packages (no virtualenv needed):
```bash
sudo apt update && sudo apt install -y python3-markdown python3-pygments
```

Make sure either `google-chrome` or `chromium` is installed:
```bash
which google-chrome chromium chromium-browser
```

**3. Start and stop the workbench**
```bash
chmod +x start_dsa_logger.sh stop_dsa_logger.sh

# Start server in background and open http://127.0.0.1:8765
./start_dsa_logger.sh

# Stop the background server cleanly after finishing your entry
./stop_dsa_logger.sh
```

---

### Windows (10 / 11)

**1. Prerequisites**
- Install [Python 3.10+](https://www.python.org/downloads/windows/) and check **"Add python.exe to PATH"** during setup.
- **Microsoft Edge** (already built into Windows 10/11) or **Google Chrome** is detected automatically for PDF generation.

**2. Clone and install dependencies (PowerShell)**
```powershell
git clone https://github.com/SreeHz/dsa-atelier.git
cd dsa-atelier

py -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

**3. Start and stop the workbench**

Double-click the batch files in File Explorer, or run them from PowerShell / Command Prompt:
```powershell
# Start server in background and open http://127.0.0.1:8765
.\start_dsa_logger.bat

# Stop the background server cleanly after finishing your entry
.\stop_dsa_logger.bat
```

> **Windows PDF Lock Note:** On Windows, desktop PDF viewers like Adobe Acrobat lock an open PDF file on disk. If you keep `DSA_Master_Log.pdf` open in Acrobat while pressing `EXECUTE`, Windows will refuse to overwrite it. View the PDF using the **`Open PDF`** button in the browser (which never locks the file), or close Acrobat before clicking `EXECUTE`.

---

### Manual Run (Any OS)

If you prefer running the server in the foreground inside a terminal (press `Ctrl+C` to stop):

```bash
# Linux / macOS
python3 app/server.py --port 8765

# Windows
.\.venv\Scripts\python.exe app\server.py --port 8765
```

Then open **`http://127.0.0.1:8765`** in your browser.

---

## Configuration

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `DSA_LOGGER_PORT` | `8765` | Local port used by the launcher scripts (`127.0.0.1` only). |
| `DSA_CHROME_PATH` | *(auto-detected)* | Explicit path to Chrome, Chromium, or Edge binary if installed in a non-standard location. |

Example custom browser path on Windows (PowerShell):
```powershell
$env:DSA_CHROME_PATH = "C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
.\start_dsa_logger.bat
```

---

## Repository Structure

```text
dsa-atelier/
├── app/
│   ├── server.py          # Local-only ThreadingHTTPServer & REST API
│   ├── storage.py         # Atomic JSON persistence, backups, streak & heatmap stats
│   ├── math_renderer.py   # Offline LaTeX-to-HTML renderer & fence auto-repair
│   ├── pdf_generator.py   # A4 Monograph HTML/CSS & headless browser PDF compiler
│   ├── static/
│   │   ├── index.html     # Three-window Atelier workbench & Active Recall modal
│   │   ├── styles.css     # Daylight Paper & Late-Night Lab themes
│   │   └── app.js         # Editor ergonomics, stopwatch, heatmap, EXECUTE pipeline
│   └── tests/
│       └── test_app.py    # Unit, API, PDF page-count, and stress test suite
├── docs/assets/           # Screenshots for documentation
├── requirements.txt       # Python dependencies (markdown, pygments)
├── start_dsa_logger.sh    # Linux launcher
├── stop_dsa_logger.sh     # Linux graceful stopper
├── start_dsa_logger.bat   # Windows launcher
├── stop_dsa_logger.bat    # Windows stopper
└── .gitignore             # Excludes personal data/, DSA_Master_Log.pdf, and venvs
```

Generated at runtime (gitignored so your personal study logs stay strictly local):
- `data/dsa_logs.json` — Structured archive of all chapters and logged problems.
- `data/backups/` — Rolling timestamped JSON snapshots (automatically keeps the latest 30).
- `DSA_Master_Log.pdf` — Your single continuously updated master PDF.

---

## Running the Test Suite

All tests execute inside isolated temporary directories and never touch your personal `data/` or `DSA_Master_Log.pdf`:

```bash
# Linux
python3 -m unittest discover -s app/tests -v

# Windows
.\.venv\Scripts\python.exe -m unittest discover -s app\tests -v
```

Covers clean 16-chapter initialization, offline LaTeX math and unclosed fence repair, rolling backup pruning, 84-day heatmap and streak logic, full REST API CRUD and path-traversal protection, exact PDF page counts (17-page baseline + single blank pages for unsolved chapters), and 15,000+ character multi-page ASCII trace rendering.
