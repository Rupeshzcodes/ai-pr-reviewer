"""Unit tests for the Automated GitHub PR Code Reviewer."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from google.genai import errors

from src.ai_reviewer import LGTM_MESSAGE, AICodeReviewer
from src.github_client import GitHubPRClient, should_ignore_file


class TestFileFiltering(unittest.TestCase):
    """Verify lockfiles, media assets, and build artifacts are ignored."""

    def test_ignores_lockfiles(self) -> None:
        for filename in (
            "package-lock.json",
            "frontend/yarn.lock",
            "poetry.lock",
            "Pipfile.lock",
        ):
            with self.subTest(filename=filename):
                self.assertTrue(should_ignore_file(filename))

    def test_ignores_binary_and_media_files(self) -> None:
        for filename in (
            "assets/logo.png",
            "docs/diagram.JPG",
            "icons/favicon.ico",
            "archive/release.zip",
            "docs/spec.pdf",
            "images/banner.svg",
        ):
            with self.subTest(filename=filename):
                self.assertTrue(should_ignore_file(filename))

    def test_ignores_minified_and_build_artifacts(self) -> None:
        for filename in (
            "static/app.min.js",
            "static/styles.min.css",
            "dist/bundle.js",
            "build/output.py",
            "src/__pycache__/main.cpython-311.pyc",
        ):
            with self.subTest(filename=filename):
                self.assertTrue(should_ignore_file(filename))

    def test_keeps_valid_source_files(self) -> None:
        for filename in (
            "src/ai_reviewer.py",
            "app/main.ts",
            "README.md",
            ".github/workflows/ai-review.yml",
        ):
            with self.subTest(filename=filename):
                self.assertFalse(should_ignore_file(filename))


class TestGitHubPRClient(unittest.TestCase):
    """Verify PR diff extraction, filtering, truncation, and comment posting."""

    @patch("src.github_client.Github")
    def test_get_pr_diff_filters_ignored_and_empty_patches(
        self, mock_github_cls: MagicMock
    ) -> None:
        mock_files = [
            SimpleNamespace(filename="package-lock.json", status="modified", patch="+lock"),
            SimpleNamespace(filename="logo.png", status="added", patch=None),
            SimpleNamespace(filename="src/empty.py", status="modified", patch=None),
            SimpleNamespace(
                filename="src/app.py",
                status="modified",
                patch="@@ -1,1 +1,2 @@\n+print('hello')",
            ),
        ]
        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        mock_github_cls.return_value.get_repo.return_value = mock_repo

        client = GitHubPRClient(token="fake-github-token")
        diff = client.get_pr_diff("owner/repo", 42)

        self.assertIn("### File: src/app.py (modified)", diff)
        self.assertIn("+print('hello')", diff)
        self.assertNotIn("package-lock.json", diff)
        self.assertNotIn("logo.png", diff)
        self.assertNotIn("src/empty.py", diff)

    @patch("src.github_client.Github")
    def test_get_pr_diff_truncates_at_max_chars(self, mock_github_cls: MagicMock) -> None:
        mock_files = [
            SimpleNamespace(filename="src/a.py", status="modified", patch="+" + ("a" * 100)),
            SimpleNamespace(filename="src/b.py", status="modified", patch="+" + ("b" * 100)),
        ]
        mock_pr = MagicMock()
        mock_pr.get_files.return_value = mock_files
        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        mock_github_cls.return_value.get_repo.return_value = mock_repo

        client = GitHubPRClient(token="fake-github-token")
        diff = client.get_pr_diff("owner/repo", 1, max_chars=160)

        self.assertIn("src/a.py", diff)
        self.assertNotIn("src/b.py", diff)
        self.assertIn("Diff truncated at 160 characters", diff)

    @patch("src.github_client.Github")
    def test_post_pr_comment_adds_header(self, mock_github_cls: MagicMock) -> None:
        mock_pr = MagicMock()
        mock_repo = MagicMock()
        mock_repo.get_pull.return_value = mock_pr
        mock_github_cls.return_value.get_repo.return_value = mock_repo

        client = GitHubPRClient(token="fake-github-token")
        client.post_pr_comment("owner/repo", 7, LGTM_MESSAGE)

        mock_pr.create_issue_comment.assert_called_once_with(
            f"## 🤖 Automated AI Code Review\n\n{LGTM_MESSAGE}"
        )


class TestAICodeReviewer(unittest.TestCase):
    """Verify AICodeReviewer behavior for empty and valid diffs without live API calls."""

    @patch("src.ai_reviewer.genai.Client")
    def test_empty_diff_skips_api_call(self, mock_client_cls: MagicMock) -> None:
        reviewer = AICodeReviewer(api_key="fake-gemini-key")

        for empty_diff in ("", "   \n\t  "):
            with self.subTest(empty_diff=repr(empty_diff)):
                result = reviewer.review_diff(empty_diff)
                self.assertEqual(result, LGTM_MESSAGE)

        mock_client_cls.return_value.models.generate_content.assert_not_called()

    @patch("src.ai_reviewer.genai.Client")
    def test_valid_diff_calls_gemini_and_returns_markdown(
        self, mock_client_cls: MagicMock
    ) -> None:
        mock_response = SimpleNamespace(
            text="### [CRITICAL - Security] Hardcoded secret in `app.py`"
        )
        mock_generate = mock_client_cls.return_value.models.generate_content
        mock_generate.return_value = mock_response

        reviewer = AICodeReviewer(api_key="fake-gemini-key")
        result = reviewer.review_diff("### File: app.py (modified)\n```diff\n+API_KEY='123'\n```")

        self.assertIn("Hardcoded secret", result)
        mock_generate.assert_called_once()
        call_kwargs = mock_generate.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-3.5-flash-lite")
        self.assertEqual(call_kwargs["config"].temperature, 0.2)

    @patch("src.ai_reviewer.time.sleep")
    @patch("src.ai_reviewer.genai.Client")
    def test_retries_on_503_with_exponential_backoff(
        self, mock_client_cls: MagicMock, mock_sleep: MagicMock
    ) -> None:
        err_503 = errors.APIError(503, {"error": {"message": "Service unavailable"}})
        mock_generate = mock_client_cls.return_value.models.generate_content
        mock_generate.side_effect = [
            err_503,
            err_503,
            SimpleNamespace(text=LGTM_MESSAGE),
        ]

        reviewer = AICodeReviewer(api_key="fake-gemini-key")
        result = reviewer.review_diff("### File: app.py (modified)\n```diff\n+x = 1\n```")

        self.assertEqual(result, LGTM_MESSAGE)
        self.assertEqual(mock_generate.call_count, 3)
        mock_sleep.assert_has_calls([call(2.0), call(4.0)])

    @patch("src.ai_reviewer.time.sleep")
    @patch("src.ai_reviewer.genai.Client")
    def test_falls_back_to_secondary_model_when_primary_exhausted(
        self, mock_client_cls: MagicMock, mock_sleep: MagicMock
    ) -> None:
        err_503 = errors.APIError(503, {"error": {"message": "Service unavailable"}})
        mock_generate = mock_client_cls.return_value.models.generate_content
        mock_generate.side_effect = [
            err_503,
            err_503,
            err_503,
            err_503,
            SimpleNamespace(text="Fallback review result"),
        ]

        reviewer = AICodeReviewer(api_key="fake-gemini-key")
        result = reviewer.review_diff("### File: app.py (modified)\n```diff\n+x = 1\n```")

        self.assertEqual(result, "Fallback review result")
        self.assertEqual(mock_generate.call_count, 5)
        self.assertEqual(mock_generate.call_args.kwargs["model"], "gemini-3.5-flash")
        mock_sleep.assert_has_calls([call(2.0), call(4.0), call(8.0)])


if __name__ == "__main__":
    unittest.main()
