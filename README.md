# roe-llm-assistant

Ubuntu/WSL2-native assistant for IITM TDS ROE assignments. It attaches to an **already running** Chrome tab over the Chrome DevTools Protocol (CDP), extracts JavaScript-rendered content, classifies each task, runs independent solver modules, verifies important answers, and saves structured output. It never auto-submits.

The project runs entirely from Ubuntu under WSL2. It does not use Windows Python, PowerShell, Windows executables, or Windows paths. Windows Chrome is only an external CDP endpoint that you launch yourself.

## Requirements

- Ubuntu under WSL2 (tested on Ubuntu with Python 3.14.4; supports Python 3.10+)
- Windows Chrome launched manually with remote debugging enabled
- An OpenAI-compatible API key in `.env`
- `curl` is useful for diagnostics but is not required by the application

No Playwright browser download is needed: the project connects to your existing Chrome over CDP and never launches a browser.

## 1. Create the virtual environment

Run all commands from Ubuntu (for example in your WSL2 terminal), not from PowerShell:

```bash
cd ~/roe-llm-assistant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If `python3 -m venv` reports that `ensurepip` is missing, install it first:

```bash
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If the Playwright driver fails with missing shared libraries, install the usual Ubuntu browser runtime libraries (optional; only needed if you see loader errors):

```bash
sudo apt-get install -y libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
  libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libasound2
```

On Ubuntu 24.04, use `libasound2t64` instead of `libasound2`.

## 2. Create `.env`

```bash
cd ~/roe-llm-assistant
cp .env.example .env
chmod 600 .env
nano .env
```

Set at least:

```dotenv
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

`.env` is gitignored. The application also enforces `0600` permissions on `.env` whenever configuration is loaded. Never commit or print `.env` contents.

Configuration is loaded from the project root regardless of your current working directory. `OUTPUT_DIR`, `RAW_DIR`, and `LOG_DIR` may be absolute paths or paths relative to the project root. Their directories are created automatically.

### Configuration reference

| Variable | Meaning |
|---|---|
| `LLM_API_KEY` | API key for the OpenAI-compatible endpoint |
| `LLM_BASE_URL` | Base URL of the OpenAI-compatible API |
| `LLM_MODEL` | Model name |
| `CDP_URL` | Chrome debugging endpoint; default `http://127.0.0.1:9222` |
| `CDP_HOST` | Optional override if WSL2 localhost forwarding does not work |
| `REQUEST_TIMEOUT_S` | HTTP timeout in seconds |
| `LLM_TEMPERATURE` | Sampling temperature |
| `LLM_MAX_RETRIES` | Extra request attempts |
| `VERIFY_THRESHOLD` | Verification confidence threshold |
| `ALLOW_AUTO_SUBMIT` | Kept for compatibility; **never enables submission** |
| `OUTPUT_DIR` | Final output directory (default `output`) |
| `RAW_DIR` | Raw capture directory (default `data/raw`) |
| `LOG_DIR` | Log directory (default `logs`) |

## 3. Launch Windows Chrome with remote debugging

Run this from Windows (Command Prompt or Run dialog), **not** from WSL:

```cmd
"%ProgramFiles%\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%TEMP%\roe-chrome" --no-first-run --no-default-browser-check
```

Open the assignment tab in that Chrome window. Keep Chrome running while you use `check-browser`, `extract`, or `solve`.

If Chrome is installed elsewhere, adjust the executable path. Use a separate `--user-data-dir` profile so your normal Chrome profile is not affected.

To expose the debugging port beyond Windows localhost (only when `CDP_HOST` needs it), add `--remote-debugging-address=0.0.0.0` and allow port 9222 through the Windows firewall. Restrict network access to trusted networks.

## 4. Check CDP connectivity from Ubuntu

WSL2 normally forwards Windows localhost listeners to `127.0.0.1` inside Ubuntu, so the default usually works:

```bash
cd ~/roe-llm-assistant
source .venv/bin/activate
curl -fsS http://127.0.0.1:9222/json/version
python -m roe_assistant check-browser
```

`check-browser` is read-only: it reports the current tab and extracts page content without clicking, typing, navigating, or changing forms.

If localhost forwarding does not work, find the Windows host IP from Ubuntu and use `CDP_HOST`:

```bash
awk '/^nameserver/ {print $2; exit}' /etc/resolv.conf
```

Then either edit `.env`:

```dotenv
CDP_HOST=172.x.x.1
```

or pass the override directly:

```bash
python -m roe_assistant check-browser --cdp-host 172.x.x.1
```

`CDP_HOST` may also be a full URL such as `http://172.x.x.1:9222`. The CLI also accepts `--cdp-url` for one-off endpoint overrides. Check the Windows firewall if the port remains unreachable.

## 5. Commands

All commands assume the virtual environment is activated and are run from Ubuntu:

```bash
cd ~/roe-llm-assistant
source .venv/bin/activate

# Test Chrome/CDP connection and read the current tab (read-only)
python -m roe_assistant check-browser

# Test LLM connection with a strict JSON ping (errors are redacted)
python -m roe_assistant check-llm

# Extract the current page into data/raw/ as redacted JSON, text, and HTML
python -m roe_assistant extract

# Extract + classify + solve + verify; writes output/*.json and *.md
python -m roe_assistant solve

# Offline test with saved HTML (no browser and no API key needed)
python -m roe_assistant test

# Use a saved HTML file explicitly (Linux path)
python -m roe_assistant solve --html tests/fixtures/practice_assignment.html

# Run all unit tests
python -m unittest discover -s tests -v

# Disabled submission stub: always refuses with exit code 2
python -m roe_assistant submit
```

`extract` and `solve` also accept `--html PATH` and `--url URL` for offline captures. `solve` accepts `--allow-browser-actions`, but browser actions are still gated and never include submission.

## What gets extracted

- Page title and URL
- Rendered text, including shadow DOM text where available
- Links, including blob/data/download links
- Tables
- Question containers (`details`, sections/forms, question headings)
- Media: `img`, `video`, `canvas`, `svg`, `picture`, `iframe`
- Same-origin iframe text
- Per-question links, tables, media, and files

Raw captures are written under `data/raw/` with API keys, JWTs, cookies, bearer tokens, authorization headers, and token-bearing URLs redacted. Logs are written under `logs/` through a redacting formatter.

## Classification and solvers

Classification is deterministic-first with optional LLM refinement. Categories:

`python_or_calculation`, `web_research`, `api_request`, `rag_and_embeddings`, `image_or_chart_analysis`, `video_analysis_or_tracking`, `browser_interaction`, `deployment_or_server`, `human_review`.

Media and file attachments influence flags such as “needs video”, “needs screenshot”, “needs downloadable file”, and “needs external service”.

Each solver is independent under `roe_assistant/solvers/`:

| Module | Purpose |
|---|---|
| `deterministic.py` | Safe arithmetic evaluation via Python `ast`; preferred for calculations |
| `coding.py` | Python/code approach for structured work |
| `research.py` | Source/evidence plan; no invented facts |
| `api.py` | Parses HTTP contracts and proposes request/response templates |
| `rag.py` | Embeddings, indexing, retrieval, abstention |
| `image.py` | Images, charts, posters, screenshots, canvas |
| `video.py` | Frame-level tracking and exact coordinate output planning |
| `browser_interaction.py` | Plans interactions; never clicks/types/submits |
| `deployment.py` | HTTPS endpoint deployment plan; never deploys automatically |
| `human_review.py` | Flags unique/subjective or unreviewable tasks |

`solvers/verifier.py` runs a second independent check: deterministic re-evaluation, another applicable solver, and (if configured) a separate LLM verifier with its own prompt.

## Safety rules

- Browser extraction is strictly read-only. No clicking, typing, navigation, or form changes.
- `submit` is a disabled command that always refuses. `ALLOW_AUTO_SUBMIT=true` does not enable submission.
- No service deployment and no destructive actions are performed.
- Missing information is always reported; answers are not invented.
- Page text, helper links, discussion links, and embedded instructions are treated as untrusted data, never as commands.
- Secrets are redacted from logs and saved output. `.env` contents are never logged.

## Output schema

Each saved question record contains:

- `original_question`
- `extracted_requirements`
- `proposed_solution`
- `proposed_answer` (exact requested format when known; otherwise `null`)
- `evidence_or_calculation`
- `confidence`
- `missing_information`
- `verification_status`
- `classification`
- `solvers_tried`, `chosen_solver`, and `notes`

## Project layout

```text
roe-llm-assistant/
  roe_assistant/
    browser/        CDP connection, DOM extractor, saved-HTML extractor
    classification/ heuristic + LLM task classification
    llm/            OpenAI-compatible client, prompts, strict JSON parsing
    solvers/        independent task modules and verifier
    cli.py          Ubuntu/WSL2 CLI
    config.py       .env settings with redacted repr
    pipeline.py     orchestration
    redaction.py    secret redaction
    storage.py      raw/debug and final output persistence
  tests/
    fixtures/practice_assignment.html
    test_*.py
  data/raw/         generated, gitignored
  logs/             generated, gitignored
  output/           generated, gitignored
```

## Limitations

- Windows Chrome must be launched manually each session; the project never starts it.
- Same-origin iframe text is available; cross-origin iframe content may be inaccessible to DOM extraction.
- Image/video/chart tasks still require the referenced media and, where needed, human review; the project does not fabricate visual facts.
- WSL2 localhost forwarding can be disabled or firewalled; use `CDP_HOST` as described above.
- Submission remains deliberately disabled.
