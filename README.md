# GA Solver

This project takes a public assignment webpage URL, extracts its readable
question content, and asks an OpenAI model to solve the questions independently.

## 1. Create an environment

```bash
python3 -m venv venv
source venv/bin/activate       # macOS/Linux
# On Windows: venv\\Scripts\\activate
```

## 2. Install dependencies

```bash
pip install -r requirements.txt
```

For JavaScript-rendered pages, install the Playwright browser:

```bash
playwright install chromium
```

## 3. Configure the API key

```bash
cp .env.example .env
```

Edit `.env` and set your key:

```env
OPENAI_API_KEY=your_real_api_key
OPENAI_MODEL=gpt-4.1-mini
```

Keep `.env private. Do not upload it to GitHub or share it.

## 4. Run

```bash
python ga_solver.py "https://example.com/assignment"
```

Choose a model or output filename:

```bash
python ga_solver.py "https://example.com/assignment" --model gpt-4.1-mini --output my_answers.json
```

## Important limitations

- The page must be publicly accessible from your computer. Login-protected pages
  need an authenticated browser workflow, which this starter version does not add.
- The scraper uses general HTML heuristics. Some sites may need a site-specific
  extractor, especially if questions are rendered in unusual widgets.
- Playwright is attempted when the initial HTML has very little readable text.
- The model does not automatically execute code, access private files, or browse
  the internet. If a question requires these, the model should identify the
  missing capability or input rather than invent results.
- Always verify generated answers before submitting an assignment.
