"""GitHub Pull Request diff extractor and comment poster."""

from __future__ import annotations

import os
from pathlib import PurePosixPath
from github import Auth, Github

IGNORED_LOCKFILES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "poetry.lock",
        "Pipfile.lock",
    }
)

IGNORED_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".pdf",
    ".zip",
    ".min.js",
    ".min.css",
)

IGNORED_DIR_PARTS = frozenset({"dist", "build", "__pycache__"})

DEFAULT_MAX_DIFF_CHARS = 25_000


def should_ignore_file(filename: str) -> bool:
    """Return True if the file is a lockfile, binary/media asset, or build artifact."""
    normalized = filename.replace("\\", "/")
    path = PurePosixPath(normalized)
    lower_name = path.name.lower()

    if path.name in IGNORED_LOCKFILES:
        return True

    if lower_name.endswith(IGNORED_EXTENSIONS):
        return True

    if any(part in IGNORED_DIR_PARTS for part in path.parts[:-1]):
        return True

    return False


class GitHubPRClient:
    """Wrapper around PyGithub for fetching PR diffs and posting review comments."""

    def __init__(self, token: str | None = None) -> None:
        resolved_token = token or os.getenv("GITHUB_TOKEN")
        if not resolved_token:
            raise ValueError(
                "GITHUB_TOKEN is not set. Add it to your .env file or environment variables."
            )
        self.client = Github(auth=Auth.Token(resolved_token))

    def get_pr_diff(
        self,
        repo_name: str,
        pr_number: int,
        max_chars: int = DEFAULT_MAX_DIFF_CHARS,
    ) -> str:
        """Fetch and format reviewable file patches from a Pull Request."""
        repo = self.client.get_repo(repo_name)
        pr = repo.get_pull(pr_number)

        sections: list[str] = []
        total_chars = 0
        truncated = False

        for file in pr.get_files():
            if file.patch is None or should_ignore_file(file.filename):
                continue

            section = (
                f"### File: {file.filename} ({file.status})\n"
                f"```diff\n{file.patch}\n```"
            )

            separator_len = 2 if sections else 0
            if total_chars + separator_len + len(section) > max_chars:
                if not sections:
                    # Include as much of the first large file as fits within max_chars.
                    header = f"### File: {file.filename} ({file.status})\n```diff\n"
                    footer = "\n```"
                    budget = max(0, max_chars - len(header) - len(footer))
                    sections.append(f"{header}{file.patch[:budget]}{footer}")
                truncated = True
                break

            sections.append(section)
            total_chars += separator_len + len(section)

        if not sections:
            return ""

        result = "\n\n".join(sections)
        if truncated:
            result += (
                f"\n\n> ⚠️ Diff truncated at {max_chars:,} characters "
                "to stay within model token limits."
            )
        return result

    def post_pr_comment(
        self,
        repo_name: str,
        pr_number: int,
        review_markdown: str,
    ) -> None:
        """Post the formatted AI review as an issue comment on the Pull Request."""
        repo = self.client.get_repo(repo_name)
        pr = repo.get_pull(pr_number)
        body = f"## 🤖 Automated AI Code Review\n\n{review_markdown.strip()}"
        pr.create_issue_comment(body)
