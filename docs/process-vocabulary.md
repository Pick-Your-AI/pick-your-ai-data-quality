# Check vocabulary in a hand-back or issue

Run the offline checker with Python 3. YAML inputs require PyYAML. Issue-only runs use the standard library. Supply the revision of the Knowledge Base dictionary used by the hand-back. To review a vocabulary issue, export its title, body and comments to JSON (one issue per file, comments as objects with a body). Example from the Data Quality checkout:

```sh
python3 scripts/check_process_vocabulary.py --dictionary ../Knowledge-Base/dictionary/terms.json \
  --vocab ../Knowledge-Base/vocab/example.yaml --issue issue.json
```

Each flag accepts multiple files and may be repeated. All supplied files are checked. A null issue body or blank optional index, roadmap or notes section contributes no text. Explicit reference lists must still be lists of strings.

The JSON findings identify the input file and field. Structured process-term entries are checked against the supplied concept's label or aliases, definition, and any explicit status or upper class. A proposed draft process ID requires its own nonempty definition and requests review. Every definition is checked for unknown process references. An unknown process reference, inconsistent structured metadata, or a process definition copied from another process concept exits 1. An invalid input exits 2. Domain term definitions remain local to their repositories.

Review findings flag alternative wording and lines of issue text, hand-back notes, index descriptions, milestones or domain definitions that use process terms. Compare the passage with the dictionary, including distinctions such as a draft glossary versus a frozen dictionary. These findings leave the exit code at zero when no errors exist. The checker reads local files; freeze enforcement and agent-surface publication have separate owners.
