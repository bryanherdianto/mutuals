"""Runs the whole tool against the fake GitHub server."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from mutuals.cli import main
from mutuals.platforms.github import GitHubPlatform

from .fake_github import FakeGitHub

TOKEN = "secret-token"


class CliTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / ".env").write_text(f"MUTUALS_GITHUB_TOKEN={TOKEN}\n")
        clean_env = {k: v for k, v in os.environ.items() if k != "MUTUALS_GITHUB_TOKEN"}
        clean_env["no_proxy"] = "127.0.0.1"
        patcher = mock.patch.dict(os.environ, clean_env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def github(self, **lists):
        fake = FakeGitHub(**lists)
        self.addCleanup(fake.close)
        return fake

    def run_tool(self, fake, *args, answers=()):
        """Run the tool, answering its questions in order. Returns (exit code, output)."""

        class LocalGitHub(GitHubPlatform):
            def __init__(self, token):
                super().__init__(token, api_root=fake.url)

        output = io.StringIO()
        self.pauses = []
        with redirect_stdout(output), redirect_stderr(output), mock.patch(
            "builtins.input", side_effect=list(answers) + [AssertionError("unexpected question")]
        ):
            code = main(
                ["github", *args], root=self.root, platforms={"github": LocalGitHub}, sleep=self.pauses.append
            )
        self.assertNotIn(TOKEN, output.getvalue())
        return code, output.getvalue()

    def blocked(self):
        path = self.root / "state" / "github.json"
        return json.loads(path.read_text())["blocked"] if path.exists() else {}

    def test_full_sync_across_pages(self):
        fake = self.github(followers=["a", "b", "c", "d", "e"], following=["a", "x", "b", "y", "z"])
        code, output = self.run_tool(fake, answers=["y", "yes"])
        self.assertEqual(code, 0, output)
        self.assertEqual(sorted(fake.lists["following"]), ["a", "b", "c", "d", "e"])
        self.assertIn("Followed: 3. Unfollowed: 3.", output)
        self.assertEqual(self.pauses, [2.0] * 6)  # Five between changes, one before the check.
        self.assertEqual(fake.tokens, {f"Bearer {TOKEN}"})

    def test_dry_run_changes_nothing(self):
        fake = self.github(followers=["a"], following=["x"])
        code, output = self.run_tool(fake, "--dry-run")
        self.assertEqual((code, fake.changes), (0, []))
        self.assertIn("https://github.com/a", output)
        self.assertFalse((self.root / "state").exists())

    def test_no_is_the_default(self):
        fake = self.github(followers=["a"], following=["x"])
        self.run_tool(fake, answers=["", "n"])
        self.run_tool(fake, answers=[EOFError, EOFError])
        self.assertEqual(fake.changes, [])

    def test_each_question_is_separate(self):
        fake = self.github(followers=["a"], following=["x"])
        self.run_tool(fake, answers=["n", "y"])
        self.assertEqual(fake.changes, [("DELETE", "x")])

    def test_exceptions_file(self):
        (self.root / "exceptions").mkdir()
        (self.root / "exceptions" / "github.txt").write_text("# people\n\n@BreddTest  # a friend\n")
        fake = self.github(followers=["breddtest"])
        code, output = self.run_tool(fake)
        self.assertEqual((code, fake.changes), (0, []))
        self.assertIn("on your exception list (1)", output)

    def test_max_covers_both_kinds_of_change(self):
        fake = self.github(followers=["a", "b"], following=["x", "y"])
        self.run_tool(fake, "--max", "3", answers=["y", "y"])
        self.assertEqual(fake.changes, [("PUT", "a"), ("PUT", "b"), ("DELETE", "x")])

    def test_unfollowable_accounts_are_remembered_and_can_be_retried(self):
        for status in (403, 404, 422):
            with self.subTest(status=status):
                fake = self.github(followers=["spam", "ok"])
                fake.replies["PUT", "/user/following/spam"] = (status, {}, {"message": "Nope"})
                code, _ = self.run_tool(fake, "--retry-blocked", answers=["y"])
                self.assertEqual(code, 0)
                self.assertEqual(fake.lists["following"], ["ok"])
                self.assertEqual(self.blocked()["spam"]["reason"], f"{status} Nope")

                fake.changes.clear()
                _, output = self.run_tool(fake)
                self.assertEqual(fake.changes, [])
                self.assertIn(f"{status} Nope", output)

        fake.replies.clear()
        self.run_tool(fake, "--retry-blocked", answers=["y"])
        self.assertIn("spam", fake.lists["following"])
        self.assertEqual(self.blocked(), {})

    def test_follow_that_silently_does_nothing_is_remembered(self):
        fake = self.github(followers=["ghost"])
        fake.ignored.add("ghost")
        _, output = self.run_tool(fake, answers=["y"])
        self.assertIn("Followed: 0.", output)
        self.assertIn("ghost", self.blocked())

    def test_rate_limits_stop_the_run_without_blocking_anyone(self):
        limits = [
            (429, {}, {}),
            (403, {"Retry-After": "60"}, {}),
            (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1900000000"}, {}),
            (403, {}, {"message": "You have exceeded a secondary rate limit"}),
        ]
        for reply in limits:
            with self.subTest(reply=reply):
                fake = self.github(followers=["a", "b", "c"])
                fake.replies["PUT", "/user/following/b"] = reply
                code, output = self.run_tool(fake, answers=["y"])
                self.assertEqual(code, 1)
                self.assertEqual(fake.changes, [("PUT", "a"), ("PUT", "b")])
                self.assertIn("slow down", output)
                self.assertEqual(self.blocked(), {})

    def test_server_error_stops_the_run(self):
        fake = self.github(followers=["a", "b"])
        fake.replies["PUT", "/user/following/a"] = (502, {}, None)
        code, _ = self.run_tool(fake, answers=["y"])
        self.assertEqual((code, fake.changes, self.blocked()), (1, [("PUT", "a")], {}))

    def test_failed_page_stops_before_any_change(self):
        for name in ("followers", "following"):
            with self.subTest(name=name):
                fake = self.github(followers=["a", "b", "c"], following=["x", "y", "z"])
                fake.replies["GET", f"/user/{name}?page=2"] = (500, {}, {})
                code, _ = self.run_tool(fake)
                self.assertEqual((code, fake.changes), (1, []))

    def test_next_page_on_another_site_is_refused(self):
        fake = self.github()
        link = {"Link": '<https://evil.example/user/followers?page=2>; rel="next"'}
        fake.replies["GET", "/user/followers"] = (200, link, [])
        code, output = self.run_tool(fake)
        self.assertEqual(code, 1)
        self.assertIn("another site", output)

    def test_empty_followers_stops(self):
        fake = self.github(following=["x"])
        code, _ = self.run_tool(fake)
        self.assertEqual((code, fake.changes), (1, []))

    def test_followed_organizations_are_kept(self):
        fake = self.github(followers=["a"], following=["a", "org"], organizations=["org"])
        _, output = self.run_tool(fake)
        self.assertIn("Nothing to change", output)

    def test_token_problems(self):
        fake = self.github(followers=["a"])
        fake.scopes = "read:user, repo"
        code, output = self.run_tool(fake)
        self.assertEqual(code, 1)
        self.assertIn("user:follow", output)

        fake.replies["GET", "/user"] = (401, {}, {"message": "Bad credentials"})
        code, output = self.run_tool(fake)
        self.assertEqual(code, 1)
        self.assertIn("rejected the token", output)

        (self.root / ".env").unlink()
        code, output = self.run_tool(fake)
        self.assertEqual(code, 1)
        self.assertIn("No GitHub token", output)


if __name__ == "__main__":
    unittest.main()
