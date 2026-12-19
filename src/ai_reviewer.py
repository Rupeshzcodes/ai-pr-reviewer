"""AI Code Review Engine powered by Google Gemini."""

from __future__ import annotations

import os
import time
from dotenv import load_dotenv
from google import genai
from google.genai import errors, types

LGTM_MESSAGE = "✅ LGTM — No critical issues found."
TRANSIENT_STATUS_CODES = frozenset({429, 503})
DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY_SECONDS = 2.0

SYSTEM_PROMPT = """You are a Staff Software & Security Engineer performing an automated Pull Request code review.
Analyze the provided `git diff` strictly for high-signal, actionable issues in these three categories ONLY:

1. **Bugs & Edge Cases**: Logic errors, `None` dereferences, off-by-one errors, unhandled exceptions, unclosed resources (files, DB connections, sockets).
2. **Security Vulnerabilities**: Hardcoded secrets/credentials, SQL/NoSQL injection, XSS, insecure deserialization, missing authentication/authorization checks.
3. **Performance & Complexity Issues**: O(n^2) or worse nested loops, N+1 database queries, unbounded memory growth / memory leaks.

Rules:
- Ignore formatting, nitpicks, naming style, or missing docstrings unless they cause a bug.
- Focus primarily on added or modified lines (lines starting with `+`).
- For every issue found, you MUST include:
  - **File**: exact file path from the diff
  - **Line / Snippet**: the exact `+` line(s) from the diff
  - **Severity & Category**: e.g., `[CRITICAL - Security]`, `[HIGH - Bug]`, `[MEDIUM - Performance]`
  - **Explanation**: concise description of why it is a problem
  - **Suggested Fix**: a copy-pasteable Markdown code block with the corrected code
- If there are NO critical bugs, security vulnerabilities, or performance issues, respond with ONLY:
✅ LGTM — No critical issues found.
"""


class AICodeReviewer:
    """Reviews git diffs using Gemini 3.5 Flash-Lite."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-3.5-flash-lite",
        fallback_model: str | None = "gemini-3.5-flash",
        temperature: float = 0.2,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay: float = DEFAULT_BASE_DELAY_SECONDS,
    ) -> None:
        load_dotenv()
        resolved_key = api_key or os.getenv("GEMINI_API_KEY")
        if not resolved_key:
            raise ValueError(
                "GEMINI_API_KEY is not set. Add it to your .env file or environment variables."
            )

        self.model = model
        self.fallback_model = fallback_model
        self.temperature = temperature
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.client = genai.Client(api_key=resolved_key)

    def _call_model(self, model_name: str, diff_text: str) -> str:
        """Invoke Gemini for a given model name and normalize the response."""
        response = self.client.models.generate_content(
            model=model_name,
            contents=f"Please review the following git diff:\n\n{diff_text}",
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=self.temperature,
            ),
        )
        text = (response.text or "").strip()
        return text if text else LGTM_MESSAGE

    def review_diff(self, diff_text: str) -> str:
        """Analyze a unified git diff and return a Markdown code review."""
        if not diff_text or not diff_text.strip():
            return LGTM_MESSAGE

        last_error: errors.APIError | None = None
        for attempt in range(self.max_retries + 1):
            try:
                return self._call_model(self.model, diff_text)
            except errors.APIError as err:
                if err.code not in TRANSIENT_STATUS_CODES:
                    raise
                last_error = err
                if attempt < self.max_retries:
                    delay = self.base_delay * (2**attempt)
                    time.sleep(delay)

        if self.fallback_model and self.fallback_model != self.model:
            return self._call_model(self.fallback_model, diff_text)

        assert last_error is not None
        raise last_error


if __name__ == "__main__":
    SAMPLE_DIFF = """### File: app/auth_and_users.py (modified)
```diff
@@ -1,5 +1,28 @@
+import sqlite3
+
+API_SECRET_KEY = "hardcoded-internal-signing-secret-do-not-use"
+
+def get_user_by_username(username: str):
+    conn = sqlite3.connect("users.db")
+    cursor = conn.cursor()
+    query = f"SELECT id, username, role FROM users WHERE username = '{username}'"
+    cursor.execute(query)
+    return cursor.fetchone()
+
+def find_duplicate_emails(emails: list[str]) -> list[str]:
+    duplicates = []
+    for i in range(len(emails)):
+        for j in range(i + 1, len(emails)):
+            if emails[i] == emails[j] and emails[i] not in duplicates:
+                duplicates.append(emails[i])
+    return duplicates
```"""

    reviewer = AICodeReviewer()
    print("Running standalone AI Code Review on sample diff...\n")
    print(reviewer.review_diff(SAMPLE_DIFF))
