# Git hooks

Local checks before a commit or push. Turn them on once per clone:

```sh
git config --local core.hooksPath .githooks
```

| Hook | When | Refuses |
|---|---|---|
| `pre-commit` | each commit | Private paths and addresses, keys, your global email address, binary files that `binary-files.txt` does not list, and a firmware catalogue that lists files of your own. Then it [checks the code](#checks-of-the-code) |
| `commit-msg` | each commit | Messages that are not [Conventional Commits](https://www.conventionalcommits.org/), credit to an AI tool, and an author or committer address other than the one in `check-commit` |
| `pre-push` | each push | The same as `commit-msg`, for every commit the push would add |

Commits already on the remote are not checked again, so merges and release commits made on GitHub do not block a push. The
`release-please` workflow builds the changelog from the messages.

## Checks of the code

`pre-commit` runs them only for what the commit touches; a commit to the documentation needs none of these tools.

| Changed | Runs | Takes |
|---|---|---|
| Python files | `ruff check` on those files | Under a second |
| Rust files | `cargo fmt --check` for that workspace, `cargo clippy` for the changed crates | About a second, then a few. The first run builds everything they need: a minute or more |

* They read the files as they are on disk, so staged and unstaged changes in one file are looked at together.
* **A tool is missing?** The commit stops and the message says how to get it.
* **Leave one out** for a single commit: `HOOK_SKIP=clippy git commit`, or `HOOK_SKIP="clippy rustfmt ruff"`. The checks for private content still run.
  `git commit --no-verify` would switch those off too.
* Tests are not run. [Setting up](../docs/setup.md#required) has the commands.
