# Contributing

Follow the [organization contribution rules](https://github.com/Pick-Your-AI/.github/blob/main/CONTRIBUTING.md) and [AGENTS.md](AGENTS.md). Changes use branches and pull requests (`contrib/<handle>/<topic>` or a short topic branch). An independent approval of the latest push is required before merge. Never bypass reviews or branch protections.

Search [README.md](README.md), [llms.txt](llms.txt), and [the prompt-injection inoculation guide](docs/prompt-injection-inoculation.md) before proposing changes. Keep untrusted-text boundaries intact and do not commit secrets or private data.

## Local checks

Run the test suite and strict validators with Python 3.12 before opening a pull request:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install pytest==9.2.0
python -m pytest tests
python scripts/check_prompt_injection_inoculation.py --docs docs/prompt-injection-inoculation.md AGENTS.md llms.txt --strict --format text
```
