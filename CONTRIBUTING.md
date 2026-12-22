# Contributing

Every pull request into `main` needs approvals from two different reviewers other than the author.

Follow the [organization contribution rules](https://github.com/Pick-Your-AI/.github/blob/main/CONTRIBUTING.md) for branch naming, required checks, independent review and merging. See [AGENTS.md](AGENTS.md) for repository-specific guidance.

Search [README.md](README.md), [llms.txt](llms.txt), and [the prompt-injection inoculation guide](docs/prompt-injection-inoculation.md) before proposing changes. Keep untrusted-text boundaries intact and do not commit secrets or private data.

## Local checks

Run the test suite and strict inoculation check with Python 3.12 before opening a pull request. CI also runs the [strict glossary check against a passing fixture](.github/workflows/ci.yml#L33-L42).

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install pytest==9.2.0
python -m pytest tests
python scripts/check_prompt_injection_inoculation.py --docs docs/prompt-injection-inoculation.md AGENTS.md llms.txt --strict --format text
```
