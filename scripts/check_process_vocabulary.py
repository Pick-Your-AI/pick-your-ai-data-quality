"""Check process vocabulary against a caller-supplied Knowledge Base dictionary."""
import argparse
import json
import re
from pathlib import Path



META_ID = re.compile(r"(?<![\w.])term\.meta\.[\w-]+(?:\.[\w-]+)*")


def normalized(value):
    if not isinstance(value, str):
        raise ValueError("expected text")
    return " ".join(value.split())


def process_dictionary(document):
    terms = {}
    for concept in document["concepts"]:
        term_id = concept["id"]
        if term_id.startswith("term.meta."):
            if term_id in terms:
                raise ValueError(f"duplicate dictionary ID {term_id}")
            for key in ("pref_label", "definition", "status", "broader"):
                if not normalized(concept[key]):
                    raise ValueError(f"{term_id} has empty {key}")
            terms[term_id] = concept
    if not terms:
        raise ValueError("dictionary contains no process concepts")
    return terms


def load_vocab(path):
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("--vocab requires PyYAML; install it to read YAML files") from exc
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ValueError(f"invalid YAML in {path}: {exc}") from exc


def references(row, key):
    values = row.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{key} must be a list of term IDs")
    return values


class Lint:
    def __init__(self, terms):
        self.terms = terms
        self.findings = []
        labels = [re.escape(c["pref_label"]) for c in terms.values()]
        self.words = re.compile(r"(?<!\w)(?:" + "|".join(labels) + r")(?!\w)", re.I)

    def report(self, level, where, message):
        self.findings.append({"level": level, "location": where, "message": message})

    def reference(self, term_id, where):
        if term_id.startswith("term.meta.") and term_id not in self.terms:
            self.report("error", where, f"unknown process ID {term_id}")

    def prose(self, text, where, *, review_words=True):
        for n, line in enumerate(text.splitlines(), 1):
            location = f"{where}:{n}"
            ids = META_ID.findall(line)
            for term_id in sorted(set(ids)):
                self.reference(term_id, location)
            if review_words and (ids or self.words.search(line)):
                self.report("review", location, "review process-word meaning in context")

    def entry(self, row, where):
        term_id = row["id"]
        if not term_id.startswith("term.meta."):
            self.prose(row["definition"], f"{where}.definition")
            return
        concept = self.terms.get(term_id)
        if concept is None and row.get("status") != "draft":
            self.reference(term_id, where)
            return
        text = row.get("definition")
        definition = normalized(text) if text is not None else ""
        if not definition:
            self.report("error", where, f"{term_id} requires a nonempty definition")
        else:
            self.prose(text, f"{where}.definition", review_words=False)
            if any(definition == normalized(other["definition"])
                   for other_id, other in self.terms.items() if other_id != term_id):
                self.report("error", where, f"{term_id} copies another process definition")
            elif concept and definition != normalized(concept["definition"]):
                self.report("review", where, f"{term_id} definition differs; compare with the supplied dictionary")
        if concept is None:
            self.report("review", where, f"review proposed process ID {term_id}")
            return
        label = normalized(row["label"]).casefold()
        accepted = [concept["pref_label"], *concept.get("alt_labels", [])]
        if label not in {normalized(v).casefold() for v in accepted}:
            self.report("error", where, f"{term_id} label differs from the dictionary")
        for field, canonical in (("status", "status"), ("upper", "broader")):
            if field in row and row[field] != concept[canonical]:
                self.report("error", where, f"{term_id} expected {field} {concept[canonical]}")

    def vocab(self, document, source):
        rows = document["terms"]
        if not isinstance(rows, list):
            raise ValueError("expected terms list")
        for n, row in enumerate(rows):
            where = f"{source}:terms[{n}]"
            self.entry(row, where)
            for ref in references(row, "not_to_confuse_with"):
                self.reference(ref, where)
        for ref in references(document, "freeze_request"):
            self.reference(ref, f"{source}:freeze_request")
        for section, field in (("index", "what"), ("roadmap", "milestone")):
            entries = document.get(section)
            if entries is None:
                continue
            if not isinstance(entries, list):
                raise ValueError(f"{section} must be a list")
            for n, row in enumerate(entries):
                self.prose(row[field], f"{source}:{section}[{n}].{field}")
        if document.get("notes") is not None:
            self.prose(document["notes"], f"{source}:notes")

    def issue(self, issue, source):
        self.prose(issue.get("title", ""), f"{source}:title")
        if issue["body"] is not None:
            self.prose(issue["body"], f"{source}:body")
        for n, comment in enumerate(issue.get("comments", [])):
            self.prose(comment["body"], f"{source}:comments[{n}]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dictionary", type=Path, required=True)
    parser.add_argument("--vocab", type=Path, nargs="+", action="extend", default=[])
    parser.add_argument("--issue", type=Path, nargs="+", action="extend", default=[])
    args = parser.parse_args()
    if not args.vocab and not args.issue:
        parser.error("supply at least one vocabulary file or exported issue")
    try:
        lint = Lint(process_dictionary(json.loads(args.dictionary.read_text(encoding="utf-8"))))
        for path in args.vocab:
            lint.vocab(load_vocab(path), str(path))
        for path in args.issue:
            lint.issue(json.loads(path.read_text(encoding="utf-8")), str(path))
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
        parser.error(f"invalid input: {exc}")
    print(json.dumps(lint.findings, indent=2))
    return int(any(f["level"] == "error" for f in lint.findings))


if __name__ == "__main__":
    raise SystemExit(main())
