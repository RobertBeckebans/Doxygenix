# Doxygenix

AI-powered Doxygen comment generator for C++ codebases.

Doxygenix parses your C++ source through Doxygen XML output, then uses a locally running LLM (via Ollama) to generate high-quality Doxygen comments. It inserts them directly into your header and source files — idempotent, no duplicates, no manual copy-paste.

## Features

- **Function comment generation** — intelligently documents functions with `@brief`, `@details`, `@param`, `@return`, and `@throws`
- **Class comment generation** — generates structured class overview comments for header declarations
- **Architecture summaries** — produces Markdown documentation (`docs/architecture/`) with file purpose, responsibilities, control flow, and dependencies, plus `\file` Doxygen blocks in source
- **Trivial function detection** — skips AI generation for simple getters, setters, destructors, and forwarders; just writes a concise one-liner
- **Call-site analysis** — searches the codebase for real usage examples to provide context to the LLM
- **Incremental caching** — skips functions whose implementation hasn't changed since the last run
- **Configurable thinking mode** — control the LLM's reasoning depth (`auto`, `true`, `false`, `low`, `medium`, `high`)

## How It Works

```mermaid
flowchart TD
    A[Run Doxygen XML gen] --> B[Parse XML for functions & classes]
    B --> C{Has existing comment<br/>in header?}
    C -->|No| D[Collect function signature,<br/>implementation, call-sites]
    C -->|Yes| E[Skip]
    D --> F[AI Agent via Ollama<br/>generates CommentModel]
    F --> G[Render & insert Doxygen block<br/>above declaration]
    G --> H[Remove old comment from CPP]
    E --> I[Done]
    H --> I
```

## Prerequisites

- **Python** ≥ 3.14
- **Doxygen** (with `doxygen.exe` on PATH or in project root)
- **Ollama** running locally with a compatible model (e.g. `qwen3-coder`, `gemma4`, `gpt-oss:20b`)
  - Default endpoint: `http://localhost:11434/v1`

## Installation

```bash
# Clone and enter the project
cd Doxygenix

# Create virtual environment and install dependencies
uv sync
# or: pip install pydantic pydantic-ai termcolor xxhash
```

## Usage

```bash
python doxygenix.py [OPTIONS]
```

### Basic Example

```bash
# Generate comments for code/idlib/containers using qwen3-coder
python doxygenix.py --scope-dir code/idlib/containers --llm ollama/qwen3-coder
```

### Key Options

| Option | Default | Description |
|---|---|---|
| `--scope-dir` | `code/idlib/containers` | Subdirectory to process (relative to project root) |
| `--project-root` | `.` | Root of the C++ project |
| `--xml-dir` | `docs/doxygen/xml` | Doxygen XML output directory |
| `--llm` | `ollama/qwen3-coder` | Ollama model name |
| `--thinking` | `auto` | Thinking mode: `auto`, `true`, `false`, `low`, `medium`, `high` |
| `--details` | `mixed` | Detail level: `trivial`, `min`, `mixed`, `max` |
| `--max-impl` | `6000` | Max characters of implementation to send to LLM |
| `--callsite-max` | `3` | Max call-site examples to extract |
| `--callsite-context` | `30` | Lines of context around call-sites |
| `-v`, `--verbose` | off | Save chat history to `chats/` directory |
| `--cache-file` | `doxygenix_func_cache.json` | Cache file for incremental runs |
| `--skip-class-comments` | off | Skip class comment generation |
| `--update-trivial` | off | Regenerate comments when trivial/non-trivial status changes |
| `--summarize-files` | off | Generate architecture summaries: `all`, `missing`, or `markdown-only` |
| `--summarize-only` | off | Skip function comments, only generate summaries |
| `--arch-root` | `docs/architecture` | Output directory for architecture `.md` files |

### Detail Modes

- **`trivial` / `min`** — only brief one-liners, minimum LLM calls
- **`mixed`** (default) — full comments for functions with >3 parameters, trivial one-liners otherwise
- **`max`** — full heuristics; generates rich comments with `@param`, `@return`, and `@throws` where applicable

## Output

- **Header files** — Doxygen `/** ... */` blocks inserted above function/class declarations
- **Source files** — stale non-Doxygen comments cleaned up above implementations
- **`chats/`** — per-function chat history (when `-v` is enabled)
- **`docs/architecture/`** — per-file Markdown summaries (when `--summarize-files` is enabled)
- **`doxygenix_func_cache.json`** — cache of generated comments keyed by function hash

## Project Structure

```
Doxygenix/
├── doxygenix.py            # Main script
├── Doxyfile                # Full Doxygen config (HTML, LaTeX)
├── Doxyfile-xmlgen.cfg     # Minimal Doxygen config (XML only)
├── pyproject.toml          # Python project metadata
├── uv.lock                 # Locked dependencies
├── chats/                  # Per-function chat history (verbose mode)
├── code/                   # C++ source being documented
├── tools/                  # Helper utilities
└── doxy_ai_cache.json      # AI comment cache
```

## License

MIT License — see the header in `doxygenix.py`.
