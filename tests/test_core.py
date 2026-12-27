import unittest

from mutuals.core import Account, UnsafeDataError, build_plan


def accounts(*names):
    return [Account(name) for name in names]


def names(items):
    return [account.username for account in items]


class BuildPlanTest(unittest.TestCase):
    def test_follows_back_and_unfollows(self):
        plan = build_plan(accounts("fan", "mutual"), accounts("mutual", "stranger"))
        self.assertEqual(names(plan.to_follow), ["fan"])
        self.assertEqual(names(plan.to_unfollow), ["stranger"])

    def test_exceptions_are_never_changed(self):
        plan = build_plan(
            accounts("fan", "mutual"), accounts("mutual", "stranger"), exceptions={"fan", "mutual", "stranger"}
        )
        self.assertEqual((plan.to_follow, plan.to_unfollow), ([], []))
        self.assertEqual(names(plan.skipped_exceptions), ["fan", "stranger"])

    def test_case_is_ignored(self):
        plan = build_plan(accounts("Alice", "BreddTest"), accounts("alice"), exceptions={"breddtest"})
        self.assertEqual((plan.to_follow, plan.to_unfollow), ([], []))

    def test_blocked_accounts_are_not_followed_but_can_be_unfollowed(self):
        plan = build_plan(accounts("spam", "x"), accounts("x", "gone"), blocked={"spam", "gone"})
        self.assertEqual(plan.to_follow, [])
        self.assertEqual(names(plan.skipped_blocked), ["spam"])
        self.assertEqual(names(plan.to_unfollow), ["gone"])

    def test_accounts_that_cannot_follow_back_are_kept(self):
        plan = build_plan(accounts("x"), [Account("org", can_follow_back=False), Account("x")])
        self.assertEqual(plan.to_unfollow, [])

    def test_duplicates_count_once(self):
        self.assertEqual(names(build_plan(accounts("a", "a"), []).to_follow), ["a"])

    def test_empty_followers_is_refused(self):
        with self.assertRaises(UnsafeDataError):
            build_plan([], accounts("friend"))


if __name__ == "__main__":
    unittest.main()
