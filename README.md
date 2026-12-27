# mutuals

Keeps your follows mutual. It follows back people who follow you, and unfollows people you follow who don't follow you back. It shows you every change first and does nothing until you say yes.

It works with GitHub today and is built so other platforms can be added.

## Setup

You need Python 3.9 or newer. The `python3` that comes with Apple's Command Line Tools is enough, and there are no packages to install.

1. Create a [classic token](https://github.com/settings/tokens/new?scopes=user:follow&description=mutuals) with only the `user:follow` scope, and give it an expiry date.
2. Run `cp .env.example .env` and paste the token into `.env`.
3. Run `cp exceptions/github.example.txt exceptions/github.txt` and list your exceptions, one username per line. The tool never follows or unfollows anyone on this list.

Git ignores `.env`, your exception list and the `state/` folder, so they stay on your computer.

## Use

```sh
python3 -m mutuals github --dry-run   # only show what would change
python3 -m mutuals github             # show, ask, then change
```

| Option | What it does |
|---|---|
| `--dry-run` | Shows the changes without making any |
| `--max N` | Makes at most N changes in one run (default 50) |
| `--retry-blocked` | Tries accounts that couldn't be followed before |

## Good to know

- **Accounts that can't be followed:** GitHub refuses follows for some accounts, often flagged spam. The tool saves them in `state/github.json` and skips them next time.
- **Organizations:** the tool never unfollows them, because they can't follow back.
- **Errors:** if either list can't be loaded completely, nothing is changed.
- **GitHub's rules:** the [Acceptable Use Policies](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies) forbid "rank abuse, such as automated starring or following". The tool asks before each batch, waits two seconds between changes and limits each run, but using it is still at your own risk.

## Add a platform

1. Add a class in `mutuals/platforms/` that implements `Platform` from [base.py](mutuals/platforms/base.py).
2. Register it in [`PLATFORMS`](mutuals/platforms/__init__.py).

The preview, exceptions, limits and blocked accounts then work for it as `python3 -m mutuals <name>`, with its own `exceptions/<name>.txt` and `state/<name>.json`.

## Test

```sh
python3 -m unittest
```

The tests use a fake GitHub server on your computer and never contact the real one.
