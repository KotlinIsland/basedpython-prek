# basedpython-prek

[prek](https://github.com/j178/prek) hooks for [basedpython](https://github.com/KotlinIsland/basedpython):
`buff check`, `buff format` and `by check`, from the prebuilt basedpython release

```toml
# prek.toml
[[repos]]
repo = "https://github.com/KotlinIsland/basedpython-prek"
rev = "v0.0.9"
hooks = [
  { id = "buff-check", args = ["--fix"] },
  { id = "buff-format" },
  { id = "by-check" },
]
```

each tag of this repository runs the basedpython release of the same version, and a new release is
tagged here within the hour, by `mirror.py`

a hook's first run downloads that release's build for the platform from the
[basedpython releases](https://github.com/KotlinIsland/basedpython/releases), checks it against the
sha256 this repository pins for it, and keeps it in the hook's environment, so later runs need no
network. there are builds for linux (glibc and musl), macos and windows

## buff

`buff-check` and `buff-format` read `.by`, `.byi`, `.py`, `.pyi` and `.ipynb` files. run
`buff-check` with `--fix` before `buff-format`, since a fix can leave code that needs formatting

## by check

`by-check` type checks the project against the project's own environment, so every dependency
declared in its `pyproject.toml` resolves, and nothing needs repeating in the hook's
`additional_dependencies`. it runs `by check` through [uv](https://github.com/astral-sh/uv): `uv run`
locks and syncs the project, and runs this repository's version of `by` in it. like any `uv run`,
that can create or update `uv.lock` and the project's virtual environment

the whole project is checked, on every commit: a change to `b.by` can cause a diagnostic in `a.by`,
which imports it, and so can deleting it. which files `by` reports on is set in the project's own
configuration. `args` are passed to `by check`

to check with the basedpython version the project itself locks, use a local hook instead:

```toml
[[repos]]
repo = "local"
hooks = [
  { id = "by-check", name = "by check", entry = "uv run --frozen by check", language = "system", pass_filenames = false, always_run = true },
]
```
