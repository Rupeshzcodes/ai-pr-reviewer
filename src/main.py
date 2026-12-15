"""CI/CD entry point for the Automated GitHub PR Code Reviewer."""

from __future__ import annotations

import os
import sys
from dotenv import load_dotenv

from src.ai_reviewer import AICodeReviewer
from src.github_client import GitHubPRClient


def run_review() -> int:
    """Fetch PR diff, run AI review, and post comment to GitHub."""
    load_dotenv()

    github_token = os.getenv("GITHUB_TOKEN")
    gemini_api_key = os.getenv("GEMINI_API_KEY")
    repo_name = os.getenv("GITHUB_REPOSITORY")
    pr_number_raw = os.getenv("PR_NUMBER")

    missing = [
        name
        for name, val in (
            ("GITHUB_TOKEN", github_token),
            ("GEMINI_API_KEY", gemini_api_key),
            ("GITHUB_REPOSITORY", repo_name),
            ("PR_NUMBER", pr_number_raw),
        )
        if not val
    ]
    if missing:
        print(
            f"Error: Missing required environment variables: {', '.join(missing)}",
            file=sys.stderr,
        )
        return 1

    try:
        pr_number = int(pr_number_raw)  # type: ignore[arg-type]
    except ValueError:
        print(
            f"Error: PR_NUMBER must be an integer, got {pr_number_raw!r}.",
            file=sys.stderr,
        )
        return 1

    gh_client = GitHubPRClient(token=github_token)
    diff_text = gh_client.get_pr_diff(repo_name=repo_name, pr_number=pr_number)  # type: ignore[arg-type]

    if not diff_text.strip():
        print(
            f"No reviewable code changes found for {repo_name}#{pr_number}. Skipping AI review."
        )
        return 0

    reviewer = AICodeReviewer(api_key=gemini_api_key)
    review_markdown = reviewer.review_diff(diff_text)

    gh_client.post_pr_comment(
        repo_name=repo_name,  # type: ignore[arg-type]
        pr_number=pr_number,
        review_markdown=review_markdown,
    )
    print(f"Successfully posted AI code review to {repo_name}#{pr_number}.")
    return 0


if __name__ == "__main__":
    sys.exit(run_review())
