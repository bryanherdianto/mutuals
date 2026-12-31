# mutuals

Helps you keep your follows mutual. It has two separate parts:

- **[Instagram](#instagram):** a web page that shows who doesn't follow you back. You don't sign in, and you make any changes yourself.
- **[GitHub](#github):** a command-line tool that follows people back and unfollows people who don't follow you. It shows you every change first and does nothing until you say yes.

## Instagram

Instagram has no official way for an app to read your follower list or follow people for you. The page uses the copy of your lists that Instagram lets you download, so it doesn't need your password.

To run it on your computer:

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory web
```

Then open <http://localhost:8000> and follow the steps there. To share it, put the `web/` folder on any static host. There is nothing to build or install.

It shows:

- people who don't follow you back
- people you don't follow back, leaving out those you've already asked to follow

You can skip people you want to leave as they are, and save any list as a text file.

**Privacy:** the zip is read in the browser and never uploaded. The page's [content security policy](web/index.html) stops its scripts from sending data to any server. Nothing is saved, so closing or reloading the page clears your lists and choices.

**Limits:** an export shows your lists on the day it was made, so you need a new one for each check. It must cover "All time", or older followers will look like people who don't follow you. The page needs a browser version from mid-2023 or later.

## GitHub

### Setup

You need Python 3.9 or newer. There are no packages to install.

1. Create a [classic token](https://github.com/settings/tokens/new?scopes=user:follow&description=mutuals) with only the `user:follow` scope, and give it an expiry date.
2. Run `cp .env.example .env` and paste the token into `.env`.
3. Run `cp exceptions/github.example.txt exceptions/github.txt` and list your exceptions, one username per line. The tool never follows or unfollows anyone on this list.

Git ignores `.env`, your exception list and the `state/` folder, so they stay on your computer.

### Use

```sh
python3 -m mutuals
```

It shows the changes, then asks before following and again before unfollowing. Press Enter to say no. It makes at most 50 changes in one run, so run it again for the rest.

### Good to know

- **Accounts that can't be followed:** GitHub refuses follows for some accounts, often flagged spam. The tool saves them in `state/github.json` and skips them next time. Add `--retry-blocked` to try them again.
- **Organizations:** the tool never unfollows them, because they can't follow back.
- **Errors:** if either list can't be loaded completely, nothing is changed.
- **GitHub's rules:** the [Acceptable Use Policies](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies) forbid "rank abuse, such as automated starring or following". The tool asks before each batch, waits two seconds between changes and limits each run, but using it is still at your own risk.

## Test

```sh
python3 -m unittest                  # GitHub
node --test tests/export.test.mjs    # Instagram, needs Node 22.7 or newer
```

The GitHub tests use a fake server on your computer and never contact the real one. The Instagram tests use made-up exports.
