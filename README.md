# 🤖 Automated AI PR Code Reviewer (`ai-pr-reviewer`)

An automated GitHub Pull Request code reviewer powered by **Google Gemini (`gemini-3.5-flash-lite`)** and **GitHub Actions**. Every time a Pull Request is opened or updated, it extracts the relevant code diff, filters out noise (lockfiles, binaries, build artifacts), and posts actionable, security- and reliability-focused review feedback directly on the PR.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    PR["GitHub Pull Request<br/>(opened / synchronize)"] --> GHA["GitHub Actions<br/>(.github/workflows/ai-review.yml)"]
    GHA --> Main["CI Entry Point<br/>(src/main.py)"]
    Main --> GH["GitHubPRClient<br/>(src/github_client.py)"]
    GH -- "1. Fetch & filter PR diff<br/>(max 25k chars)" --> Main
    Main --> AI["AICodeReviewer<br/>(src/ai_reviewer.py)"]
    AI -- "2. Analyze diff<br/>(gemini-3.5-flash-lite, temp=0.2)" --> Gemini["Google Gemini API"]
    Gemini -- "3. Markdown review / LGTM" --> AI
    AI --> Main
    Main -- "4. Post PR comment" --> GH
    GH --> PR
```

### What It Reviews
The AI reviewer is strictly scoped to high-signal issues:
1. **Bugs & Edge Cases**: Logic errors, `None` dereferences, off-by-one errors, unhandled exceptions, unclosed resources.
2. **Security Vulnerabilities**: Hardcoded secrets, SQL/NoSQL injection, XSS, insecure deserialization, missing auth checks.
3. **Performance & Complexity**: $O(n^2)$ nested loops, N+1 queries, memory leaks.

---

## 📁 Project Structure

```text
ai-pr-reviewer/
├── .github/
│   └── workflows/
│       └── ai-review.yml      # GitHub Actions workflow
├── src/
│   ├── __init__.py
│   ├── ai_reviewer.py         # Gemini 3.5 Flash-Lite code analysis engine
│   ├── github_client.py       # PyGithub diff extractor & PR commenter
│   └── main.py                # CI/CD orchestration entry point
├── tests/
│   └── test_reviewer.py       # Unit tests (mocked GitHub & Gemini clients)
├── .env.example               # Environment variable template
├── requirements.txt           # Python dependencies
└── README.md
```

---

## 🚀 Setup Guide

### 1. Local Development Setup
1. Clone the repository and create/activate a Python 3.11+ virtual environment:
   ```bash
   python -m venv venv
   # Windows PowerShell:
   .\venv\Scripts\Activate.ps1
   # macOS/Linux:
   source venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Configure your local `.env` file:
   ```bash
   cp .env.example .env
   ```
   Fill in your `GEMINI_API_KEY` (and `GITHUB_TOKEN` if running `src.main` locally).

### 2. GitHub Actions Setup
1. Go to your GitHub repository → **Settings** → **Secrets and variables** → **Actions**.
2. Add a new **Repository secret**:
   - Name: `GEMINI_API_KEY`
   - Value: Your Google Gemini API key.
3. `GITHUB_TOKEN` is provided automatically by GitHub Actions with `contents: read` and `pull-requests: write` permissions.

---

## 🧪 Running Locally & Testing

- **Run unit tests** (no live API calls):
  ```bash
  python -m unittest discover -s tests
  ```

- **Run standalone AI reviewer demo** (uses `GEMINI_API_KEY` from `.env`):
  ```bash
  python -m src.ai_reviewer
  ```

---

## ⚙️ How the Workflow Works
1. A contributor opens or updates (`synchronize`) a Pull Request.
2. `.github/workflows/ai-review.yml` checks out the repo, sets up Python 3.11 with pip caching, and runs `python -m src.main`.
3. `GitHubPRClient.get_pr_diff()` fetches changed files, skips lockfiles (`package-lock.json`, `yarn.lock`, `poetry.lock`, `Pipfile.lock`), binary/media assets, minified files, and build directories (`dist/`, `build/`, `__pycache__/`), and caps the diff at 25,000 characters.
4. If no reviewable diff remains, the job exits cleanly with code `0`.
5. Otherwise, `AICodeReviewer.review_diff()` sends the diff to `gemini-3.5-flash-lite` (`temperature=0.2`) and `GitHubPRClient.post_pr_comment()` posts the Markdown report under `## 🤖 Automated AI Code Review`.
