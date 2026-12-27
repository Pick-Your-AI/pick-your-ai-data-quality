#!/usr/bin/env python3
"""Component-kind coverage check for Pick Your AI catalog proposals.

Reads a pick-your-ai-research tree (a working directory, or a git ref with
--ref) and reports, for every canonical kind in contracts/v1:

* real proposals: CatalogItem files under catalog/proposals/;
* contract samples: items in contracts/v1/examples/catalog.json, which are
  synthetic fixtures and are never counted as coverage;
* catalog references that do not resolve to a real proposal of the right kind;
* "real" proposals that carry synthetic markers (fixture IDs, FICTIONAL names,
  reserved example domains).

The authoritative records live in the research repository. This tool only
counts and cross-checks them; it does not fetch sources or certify claims.
Standard library only; optional --schema uses jsonschema if installed.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
PROPOSALS = 'catalog/proposals'
REGISTRY = 'contracts/v1/schemas/component-registry.json'
SAMPLES = 'contracts/v1/examples/catalog.json'
ITEM_SCHEMA = 'contracts/v1/schemas/catalog-item.schema.json'
RESERVED_HOSTS = ('example.com', 'example.org', 'example.net', 'localhost')
RESERVED_SUFFIXES = ('.example', '.invalid', '.test', '.localhost')

# (kind, spec field) -> referenced kind; mirrors contracts/v1/docs/COMPONENTS.md.
REFERENCES = {
    ('model', 'provider_ref'): 'model_provider',
    ('embedding_model', 'provider_ref'): 'model_provider',
    ('compute_profile', 'hosting_ref'): 'hosting_platform',
    ('compute_profile', 'accelerator_ref'): 'accelerator',
    ('hosting_platform', 'accelerator_refs'): 'accelerator',
    ('storage', 'hosting_ref'): 'hosting_platform',
    ('knowledge_base', 'data_source_refs'): 'data_source',
    ('vector_database', 'hosting_ref'): 'hosting_platform',
    ('mcp_server', 'tool_refs'): 'tool',
    ('integration', 'associated_tool_refs'): 'tool',
    ('training_compute', 'compute_profile_ref'): 'compute_profile',
    ('training_compute', 'storage_ref'): 'storage',
    ('training_dataset', 'data_source_refs'): 'data_source',
    ('fine_tuned_model', 'base_model_ref'): 'model',
    ('fine_tuned_model', 'training_framework_ref'): 'training_framework',
    ('fine_tuned_model', 'training_dataset_ref'): 'training_dataset',
    ('evaluation_suite', 'dataset_refs'): 'training_dataset',
    ('deployment_target', 'hosting_ref'): 'hosting_platform',
}


class Tree:
    """Read files from a directory or from a git ref without checking it out."""

    def __init__(self, root, ref=None):
        self.root, self.ref = Path(root), ref

    def _git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True,
                              capture_output=True, text=True).stdout

    def read(self, path):
        if self.ref:
            return self._git('show', f'{self.ref}:{path}')
        return (self.root / path).read_text(encoding='utf-8')

    def list_json(self, directory):
        if self.ref:
            names = self._git('ls-tree', '--name-only', f'{self.ref}:{directory}').split()
        else:
            names = [p.name for p in (self.root / directory).iterdir() if p.is_file()]
        return sorted(f'{directory}/{n}' for n in names if n.endswith('.json'))

    def label(self):
        if self.ref:
            return self._git('rev-parse', self.ref).strip()
        try:
            return self._git('rev-parse', 'HEAD').strip() + ('+dirty' if self._git('status', '--porcelain') else '')
        except (subprocess.CalledProcessError, FileNotFoundError):
            return str(self.root)


def strict_json(text):
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError(f'duplicate key {key!r}')
            out[key] = value
        return out
    return json.loads(text, object_pairs_hook=pairs)


def synthetic_markers(item):
    """Return reasons an item looks like a fixture rather than a real record."""
    reasons = []
    if 'fixture' in str(item.get('id', '')).lower():
        reasons.append('fixture ID')
    if 'FICTIONAL' in str(item.get('name', '')):
        reasons.append('FICTIONAL name')
    raw_provenance = item.get('provenance')
    provenance = raw_provenance if isinstance(raw_provenance, list) else []
    if not any(isinstance(p, dict) and isinstance(p.get('source_uri'), str) and p.get('source_uri') for p in provenance):
        reasons.append('no public source_uri')
    for entry in provenance:
        uri = entry.get('source_uri') if isinstance(entry, dict) else None
        if not uri:
            continue
        if not isinstance(uri, str):
            reasons.append(f'non-string source_uri {uri!r}')
            continue
        parts = urlsplit(uri)
        host = (parts.hostname or '').lower()
        if parts.scheme not in ('http', 'https') or not host:
            reasons.append(f'non-HTTP(S) source {uri}')
        elif host in RESERVED_HOSTS or host.endswith(RESERVED_SUFFIXES) or any(
                host.endswith('.' + h) for h in RESERVED_HOSTS):
            reasons.append(f'reserved example host {host}')
    return reasons


def ref_values(spec, field):
    value = spec.get(field)
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def analyse(tree, targets, schema=False):
    kinds = strict_json(tree.read(REGISTRY))['kinds']
    samples = strict_json(tree.read(SAMPLES))['items']
    proposals, errors = [], []
    for path in tree.list_json(PROPOSALS):
        try:
            item = strict_json(tree.read(path))
        except ValueError as exc:
            errors.append(f'{path}: {exc}')
            continue
        if (
            not isinstance(item, dict)
            or not isinstance(item.get('id'), str)
            or not item['id'].strip()
            or not isinstance(item.get('kind'), str)
            or not item['kind'].strip()
        ):
            errors.append(f'{path}: not a CatalogItem (requires non-empty string id and kind)')
            continue
        proposals.append((path, item))

    validator = None
    if schema:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        schemas = [strict_json(tree.read(f'contracts/v1/schemas/{n}'))
                   for n in ('catalog-item.schema.json', 'common.schema.json')]
        registry = Registry().with_resources((s['$id'], Resource.from_contents(s)) for s in schemas)
        validator = Draft202012Validator(schemas[0], registry=registry)

    by_id, synthetic = {}, []
    for path, item in proposals:
        if item['kind'] not in kinds:
            errors.append(f"{path}: unknown kind {item['kind']!r}")
        if item.get('id') in by_id:
            errors.append(f"{path}: duplicate id {item['id']}")
        by_id[item.get('id')] = item
        marks = synthetic_markers(item)
        if marks:
            synthetic.append({'path': path, 'id': item.get('id'), 'reasons': marks})
        if validator:
            for err in validator.iter_errors(item):
                errors.append(f"{path}: /{'/'.join(map(str, err.absolute_path))}: {err.message}")

    synthetic_ids = {s['id'] for s in synthetic}
    unresolved = []
    for path, item in proposals:
        raw_spec = item.get('spec')
        if raw_spec is not None and not isinstance(raw_spec, dict):
            errors.append(f'{path}: spec must be an object')
            continue
        spec = raw_spec or {}
        for (kind, field), target in REFERENCES.items():
            if item['kind'] != kind:
                continue
            for ref in ref_values(spec, field):
                hit = None if (not isinstance(ref, str) or ref in synthetic_ids) else by_id.get(ref)
                if hit is None or hit['kind'] != target:
                    unresolved.append({'path': path, 'field': field, 'ref': ref, 'expected_kind': target,
                                       'found_kind': hit['kind'] if hit else None})

    rows = []
    for kind, meta in kinds.items():
        real = sorted(i['id'] for _, i in proposals if i['kind'] == kind and i['id'] not in synthetic_ids)
        sample = sorted(i['id'] for i in samples if i.get('kind') == kind)
        target = targets.get('per_kind', {}).get(kind, targets['default_minimum'])
        gap = targets.get('documented_gaps', {}).get(kind)
        if len(real) >= target:
            state = 'met'
        elif gap and (real or gap.get('allows_zero')):
            state = 'documented_gap'
        elif real:
            state = 'below_target'
        else:
            state = 'missing'
        rows.append({'kind': kind, 'tier': meta['tier'], 'real': len(real), 'samples': len(sample), 'target': target,
                     'state': state, 'real_ids': real, 'gap': gap})
    return {'source': tree.label(), 'proposal_files': len(proposals), 'kinds': rows,
            'unresolved_references': unresolved, 'synthetic_in_proposals': synthetic, 'errors': errors}


def markdown(report, focus=None):
    lines = [f"Source: `{report['source']}` · proposal files: {report['proposal_files']}", '',
             '| Tier | Kind | Real proposals | Contract samples (not counted) | Target | State |',
             '|---|---|---:|---:|---:|---|']
    for row in report['kinds']:
        if focus and row['kind'] not in focus:
            continue
        lines.append(f"| {row['tier']} | `{row['kind']}` | {row['real']} | {row['samples']} | {row['target']} | {row['state']} |")
    for key, title in (('unresolved_references', 'Unresolved references'),
                       ('synthetic_in_proposals', 'Synthetic markers in proposals'), ('errors', 'Errors')):
        if report[key]:
            lines += ['', f'**{title}**', ''] + [f'- `{json.dumps(x, sort_keys=True)}`' for x in report[key]]
    gaps = [r for r in report['kinds'] if r['gap'] and (not focus or r['kind'] in focus)]
    if gaps:
        lines += ['', '**Documented gaps**', ''] + [f"- `{r['kind']}`: {r['gap']['reason']}" for r in gaps]
    return '\n'.join(lines) + '\n'


def failures(report, strict):
    bad = list(report['errors'])
    bad += [f"unresolved {u['field']} {u['ref']} in {u['path']}" for u in report['unresolved_references']]
    bad += [f"synthetic markers in {s['path']}: {', '.join(s['reasons'])}" for s in report['synthetic_in_proposals']]
    bad += [f"kind {r['kind']} has no real proposals" for r in report['kinds'] if r['state'] == 'missing']
    if strict:
        bad += [f"kind {r['kind']} below target ({r['real']}/{r['target']})" for r in report['kinds']
                if r['state'] in ('below_target', 'documented_gap')]
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('research', help='path to a pick-your-ai-research checkout or git directory')
    ap.add_argument('--ref', help='read this git ref instead of the working tree')
    ap.add_argument('--targets', default=str(HERE / 'targets.json'))
    ap.add_argument('--format', choices=('markdown', 'json'), default='markdown')
    ap.add_argument('--focus', action='store_true', help='only show kinds listed in targets.json "focus"')
    ap.add_argument('--schema', action='store_true', help='also validate items against the v1 schema (needs jsonschema)')
    ap.add_argument('--strict', action='store_true', help='fail on below-target kinds, including documented gaps')
    args = ap.parse_args(argv)
    targets = strict_json(Path(args.targets).read_text(encoding='utf-8'))
    try:
        report = analyse(Tree(args.research, args.ref), targets, schema=args.schema)
    except ImportError as exc:
        print(f'ERROR: --schema requires jsonschema and referencing ({exc})', file=sys.stderr)
        return 2
    focus = set(targets.get('focus', [])) if args.focus else None
    print(json.dumps(report, indent=2) if args.format == 'json' else markdown(report, focus), end='')
    bad = failures(report, args.strict)
    for line in bad:
        print(f'FAIL: {line}', file=sys.stderr)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
