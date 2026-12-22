#!/usr/bin/env python3
"""Offline exact-ID audit of the research catalog proposals at a pinned commit.

Reads every ``catalog/proposals/*.json`` blob straight from git objects (no
checkout, no network) and writes a per-record reviewer worksheet plus an
actionable exception list. It is an automated pre-check only: it never sets,
implies or attests second-person human verification.

Usage (from this directory):

    python3 audit.py --repo /path/to/pick-your-ai-research
    python3 audit.py --repo ... --source-checks out/source-checks.json

Optional dependency: ``jsonschema`` (the research repo pins 4.25.1) for the
frozen contracts/v1 schema check. Without it pass ``--skip-schema``; the
worksheet then says ``not-run`` instead of guessing.
"""
import argparse
import csv
import io
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit, unquote

HERE = Path(__file__).resolve().parent
PROPOSALS = 'catalog/proposals'
NOT_ATTESTED = 'none: automated pre-check only; no human review recorded'

# Mirrors scripts/validate_research.py REFERENCES at the pinned commit.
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

SEVERITIES = ('blocker', 'fix', 'review', 'info')

WORKSHEET_FIELDS = [
    'id', 'file', 'blob_sha', 'kind', 'tier', 'name', 'version', 'status',
    'billing_class', 'updated_at', 'id_style', 'schema_v1', 'provenance_count',
    'distinct_sources', 'source_hosts', 'verification_status_values',
    'source_classes', 'version_anchored', 'digest_claims', 'research_refs',
    'online_sources', 'exception_codes', 'blockers', 'fixes', 'reviews',
    'automation_attestation',
    # Human reviewer columns. Left blank by automation, always.
    'reviewer_1', 'reviewer_1_date', 'reviewer_1_outcome', 'reviewer_1_notes',
    'reviewer_2', 'reviewer_2_date', 'reviewer_2_outcome', 'reviewer_2_notes',
    'sources_rechecked_at', 'proposed_verification_status', 'research_pr',
]
REVIEWER_FIELDS = WORKSHEET_FIELDS[WORKSHEET_FIELDS.index('reviewer_1'):]
EXCEPTION_FIELDS = ['severity', 'code', 'id', 'file', 'subject', 'detail', 'suggested_action']

HEX40 = re.compile(r'\b[0-9a-f]{40}\b')
HEX64 = re.compile(r'\b[0-9a-f]{64}\b')
DATE_VERSION = re.compile(r'^\d{4}-\d{2}-\d{2}')


# --------------------------------------------------------------------------- git

def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True,
                          capture_output=True).stdout


def load_records(repo, commit):
    """Return [(path, blob_sha, raw_bytes)] for every proposal JSON at commit."""
    listing = git(repo, 'ls-tree', '-r', '-z', commit, '--', PROPOSALS + '/').decode()
    entries = []
    for line in filter(None, listing.split('\0')):
        meta, path = line.split('\t', 1)
        _mode, kind, sha = meta.split()
        if kind == 'blob' and path.endswith('.json'):
            entries.append((path, sha))
    entries.sort()
    if not entries:
        return []
    batch = subprocess.run(['git', '-C', str(repo), 'cat-file', '--batch'], check=True,
                           input=''.join(f'{sha}\n' for _p, sha in entries).encode(),
                           capture_output=True).stdout
    out, pos = [], 0
    for path, sha in entries:
        header_end = batch.index(b'\n', pos)
        size = int(batch[pos:header_end].split()[2])
        start = header_end + 1
        out.append((path, sha, batch[start:start + size]))
        pos = start + size + 1
    return out


def show_json(repo, commit, path):
    return json.loads(git(repo, 'show', f'{commit}:{path}'))


def research_refs(repo, commit, needle):
    """Repo paths (outside the proposal directory) that mention needle exactly."""
    proc = subprocess.run(['git', '-C', str(repo), 'grep', '-l', '-F', '-e', needle, commit,
                           '--', '.', f':(exclude){PROPOSALS}'],
                          capture_output=True, text=True)
    if proc.returncode not in (0, 1):
        raise RuntimeError(proc.stderr)
    return sorted(line.split(':', 1)[1] for line in proc.stdout.splitlines() if line)


# ----------------------------------------------------------------------- parsing

def strict_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate JSON object key {key!r}')
            result[key] = value
        return result

    def constant(value):
        raise ValueError(f'non-finite JSON number {value}')

    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=constant)


def make_schema_check(repo, commit):
    from jsonschema import Draft202012Validator, FormatChecker
    from referencing import Registry, Resource
    names = git(repo, 'ls-tree', '--name-only', commit, 'contracts/v1/schemas/').decode().split()
    schemas = {Path(n).name: show_json(repo, commit, n) for n in names if n.endswith('.schema.json')}
    registry = Registry().with_resources((s['$id'], Resource.from_contents(s)) for s in schemas.values())
    validator = Draft202012Validator(schemas['catalog-item.schema.json'], registry=registry,
                                     format_checker=FormatChecker())

    def check(item):
        return sorted(f"/{'/'.join(map(str, e.absolute_path))}: {e.message}"
                      for e in validator.iter_errors(item))
    return check


# ------------------------------------------------------------------ classifiers

def id_style(ident, kind):
    if ident.startswith(f'cat.{kind}.'):
        return 'cat.<kind>.<slug>'
    if ident.startswith(f'{kind}.'):
        return '<kind>.<slug>'
    head = re.split(r'[-._]', ident, maxsplit=1)[0]
    if head in {'evaluation', 'inference', 'monitoring'}:
        return f'{head}-<slug>'
    return '<slug>'


def norm_version(version):
    return version.lower().lstrip('v')


def classify_source(uri, version):
    """Return (class, suggested_pinned_locator_or_empty)."""
    parts = urlsplit(uri)
    host, path = parts.hostname or '', unquote(parts.path)
    v = norm_version(version)
    if host == 'github.com' and parts.path.startswith('/Pick-Your-AI/'):
        return 'self-citation', ''
    if HEX40.search(path) or host == 'files.pythonhosted.org':
        return 'immutable', ''
    if host in {'github.com', 'raw.githubusercontent.com'}:
        m = re.match(r'(/[^/]+/[^/]+)(?:/(blob|tree))?/(main|master|HEAD)(/.*)?$', parts.path)
        if m:
            base = m.group(1)
            rest = m.group(4) or ''
            kind = m.group(2) or ''
            tag = 'v' + v if not version.startswith('v') else version
            pinned = (f'https://github.com{base}/{kind or "blob"}/{tag}{rest}' if host == 'github.com'
                      else f'https://raw.githubusercontent.com{base}/{tag}{rest}')
            return 'moving-pinnable', pinned
        return ('versioned' if v and v in path.lower() else 'live-page'), ''
    if host == 'pypi.org':
        m = re.match(r'/pypi/([^/]+)/json$', parts.path)
        if m:
            return 'moving-pinnable', f'https://pypi.org/pypi/{m.group(1)}/{version}/json'
        return ('versioned' if re.match(r'/(pypi|project)/[^/]+/[^/]+/', parts.path) else 'live-page'), ''
    if host == 'registry.npmjs.org':
        segments = parts.path.strip('/').split('/')
        pkg_len = 2 if segments[0].startswith('@') else 1
        if len(segments) == pkg_len:
            return 'moving-pinnable', f'https://registry.npmjs.org/{"/".join(segments)}/{version}'
        return 'versioned', ''
    if host == 'registry.modelcontextprotocol.io' and parts.path.endswith('/versions/latest'):
        return 'moving-pinnable', uri[:-len('latest')] + version
    if '/latest/' in path or path.endswith('/latest'):
        return 'live-page', ''
    if v and not DATE_VERSION.match(version) and v in path.lower():
        return 'versioned', ''
    return 'live-page', ''


def pin_candidates(uri, version):
    """Version-pinned locators to try for a mutable one, most conventional first."""
    cls, suggestion = classify_source(uri, version)
    if cls != 'moving-pinnable':
        return []
    out = [suggestion]
    bare = version[1:] if version.startswith('v') else version
    if '/blob/v' in suggestion or 'githubusercontent.com' in suggestion:
        m = re.match(r'(https://(?:github\.com|raw\.githubusercontent\.com)/[^/]+/([^/]+)/(?:blob/)?)v?' + re.escape(bare) + r'(/.*)?$',
                     suggestion)
        if m:
            prefix = m.group(1)
            for tag in (bare, f'{m.group(2)}@{bare}', f'{m.group(2)}=={bare}'):
                out.append(f'{prefix}{tag}{m.group(3) or ""}')
    if suggestion.startswith('https://registry.modelcontextprotocol.io/') and not version.startswith('v'):
        out.append(suggestion[:-len(version)] + 'v' + version)
    return out


# ------------------------------------------------------------------------ audit

def audit(repo, commit, schema_check=None, source_checks=None, expected_count=None):
    raw_records = load_records(repo, commit)
    rows, exceptions = [], []

    def exc(severity, code, rec_id, file, subject, detail, action):
        assert severity in SEVERITIES
        exceptions.append(dict(severity=severity, code=code, id=rec_id, file=file,
                               subject=subject, detail=detail, suggested_action=action))

    registry = show_json(repo, commit, 'contracts/v1/schemas/component-registry.json')['kinds']
    online = {}
    if source_checks:
        online = {c['uri']: c for c in source_checks.get('checks', [])}
    digest_checks = defaultdict(list)
    for d in (source_checks or {}).get('digest_checks', []):
        digest_checks[d['file']].append(d)

    items, parsed = {}, []
    for path, blob, raw in raw_records:
        file = Path(path).name
        try:
            item = strict_json(raw)
            if not isinstance(item, dict):
                raise ValueError('top level is not an object')
        except (ValueError, UnicodeDecodeError) as error:
            exc('blocker', 'PARSE', '', file, path, str(error), 'Fix the JSON so it decodes unambiguously.')
            continue
        parsed.append((path, blob, file, item))
        ident = item.get('id')
        if isinstance(ident, str):
            if ident in items:
                exc('blocker', 'DUP-ID', ident, file, ident,
                    f'ID also used by {items[ident][0]}', 'Give each record a unique ID.')
            else:
                items[ident] = (file, item)

    if expected_count is not None and len(raw_records) != expected_count:
        exc('blocker', 'COUNT', '', PROPOSALS, 'record count',
            f'{len(raw_records)} JSON files at {commit}; expected {expected_count}',
            'Reconcile the issue count with the pinned commit before review.')

    names = defaultdict(list)
    for _path, _blob, file, item in parsed:
        names[re.sub(r'\s*\(.*?\)\s*', ' ', str(item.get('name', ''))).strip().lower()].append(file)

    for path, blob, file, item in parsed:
        ident = item.get('id', '')
        kind = item.get('kind', '')
        version = str(item.get('version', ''))
        prov = item.get('provenance') if isinstance(item.get('provenance'), list) else []
        codes = []

        def flag(severity, code, subject, detail, action):
            codes.append((severity, code))
            exc(severity, code, ident, file, subject, detail, action)

        # Structure ---------------------------------------------------------
        if schema_check is None:
            schema_result = 'not-run'
        else:
            problems = schema_check(item)
            schema_result = 'pass' if not problems else 'fail'
            for problem in problems:
                flag('blocker', 'SCHEMA', 'contracts/v1 catalog-item', problem,
                     'Correct the record against the frozen v1 schema; do not edit the schema.')
        if kind in registry and item.get('tier') != registry[kind]['tier']:
            flag('blocker', 'TIER', 'tier', f"{item.get('tier')} != registry {registry[kind]['tier']}",
                 'Use the tier from component-registry.json.')
        if 'fixture' in ident.lower():
            flag('blocker', 'FIXTURE-ID', 'id', ident, 'Synthetic fixtures do not belong in proposals.')
        spec = item.get('spec') if isinstance(item.get('spec'), dict) else {}
        for (k, field), target_kind in REFERENCES.items():
            if kind != k or field not in spec:
                continue
            values = spec[field] if isinstance(spec[field], list) else [spec[field]]
            for target in values:
                hit = items.get(target)
                if hit is None or hit[1].get('kind') != target_kind:
                    flag('blocker', 'REF', f'spec.{field}', f'{target} unresolved or not {target_kind}',
                         'Point the reference at an existing record of the right kind.')
        if not str(item.get('description', '')).strip():
            flag('review', 'NO-DESCRIPTION', 'description', 'optional v1 field is absent',
                 'Reviewer confirms name/spec are self-explanatory or adds a description.')

        # Timestamps ----------------------------------------------------------
        updated = str(item.get('updated_at', ''))
        late = [p.get('checked_at', '') for p in prov
                if isinstance(p, dict) and str(p.get('checked_at', '')) > updated]
        if late and updated:
            flag('review', 'CHECKED-AFTER-UPDATE', 'checked_at',
                 f'checked_at {max(late)} is after updated_at {updated}',
                 'Bump updated_at or confirm the later check changed nothing.')

        # Sources -------------------------------------------------------------
        uris = [p.get('source_uri', '') for p in prov if isinstance(p, dict)]
        statuses = Counter(p.get('verification_status', '') for p in prov if isinstance(p, dict))
        classes = Counter()
        anchored = False
        seen_pairs = Counter((p.get('source_uri'), p.get('notes')) for p in prov if isinstance(p, dict))
        for (uri, _notes), count in seen_pairs.items():
            if count > 1:
                flag('fix', 'DUP-PROVENANCE', uri, f'{count} identical provenance entries',
                     'Drop the repeated entry.')
        for uri in dict.fromkeys(uris):
            if not uri:
                flag('blocker', 'NO-SOURCE', 'provenance', 'entry without source_uri',
                     'Every proposal provenance entry needs a public source URL.')
                continue
            cls, suggestion = classify_source(uri, version)
            candidates = pin_candidates(uri, version)
            reachable = [c for c in candidates if online.get(c, {}).get('ok')]
            if reachable:
                suggestion = reachable[0]
            classes[cls] += 1
            if cls in {'immutable', 'versioned'}:
                anchored = True
            if cls == 'moving-pinnable':
                if reachable:
                    action = f'Re-check the claim and cite the version-pinned locator {suggestion} (resolved online).'
                elif candidates and all(c in online for c in candidates):
                    action = 'Re-check the claim and cite a release tag or commit locator (no conventional candidate resolved; see PIN-UNAVAILABLE).'
                else:
                    action = f'Re-check the claim and cite a version-pinned locator, e.g. {suggestion} (not checked online).'
                flag('fix', 'SRC-MOVING', uri, 'mutable locator (branch head, unversioned registry document or "latest")',
                     action)
            elif cls == 'self-citation':
                flag('review', 'SRC-SELF', uri, 'project-authored source in the Pick-Your-AI organization',
                     'Confirm this is a project policy record; external facts need an external source.')
            check = online.get(uri)
            if check is not None and not check.get('ok'):
                flag('blocker' if check.get('status') in (404, 410) else 'review', 'SRC-UNREACHABLE', uri,
                     f"HTTP {check.get('status')} {check.get('error', '')} on {check.get('checked_at', '')[:10]}".strip(),
                     'Find the moved source or a replacement and re-check the claim.')
            if candidates and not reachable and all(c in online for c in candidates):
                flag('review', 'PIN-UNAVAILABLE', uri,
                     'no conventional version-pinned locator was reachable: ' + ', '.join(
                         f"{c} (HTTP {online[c].get('status')})" for c in candidates),
                     'Find the release tag or commit that matches this version before pinning.')
        if set(statuses) != {'verified'}:
            flag('review', 'UNVERIFIED', 'provenance[].verification_status',
                 ', '.join(f'{k}={v}' for k, v in sorted(statuses.items())),
                 'Needs an independent second-person check; automation cannot change this.')
        date_versioned = bool(DATE_VERSION.match(version))
        if not anchored and not date_versioned and kind != 'cost_policy':
            flag('fix', 'VERSION-UNANCHORED', 'version', f'no source locator pins version {version!r}',
                 'Add a source whose URL is fixed to this version (release tag, versioned registry document or commit).')
        if len(set(uris)) == 1:
            flag('review', 'SINGLE-SOURCE', 'provenance', '1 distinct source',
                 'Reviewer confirms one source covers every spec field.')
        digests = sum(len(HEX64.findall(str(p.get('notes', '')))) for p in prov if isinstance(p, dict))
        checked = digest_checks.get(file, [])
        digest_cell = f'claimed={digests}'
        if checked:
            digest_cell += ' ' + ' '.join(f'{r}={n}' for r, n in sorted(Counter(d['result'] for d in checked).items()))
        for d in checked:
            if d['result'] == 'mismatch':
                flag('blocker', 'DIGEST-MISMATCH', d['uri'], d['detail'],
                     'Re-download the archive and correct the recorded SHA256.')

        # Duplication --------------------------------------------------------
        key = re.sub(r'\s*\(.*?\)\s*', ' ', str(item.get('name', ''))).strip().lower()
        others = [f for f in names[key] if f != file]
        if others:
            flag('review', 'DUP-NAME', 'name', f'same base name as {", ".join(others)}',
                 'Confirm these are distinct items (variant/transport split), not duplicates.')

        refs = research_refs(repo, commit, ident) if ident else []
        if not refs:
            flag('review', 'NO-RESEARCH-REF', 'traceability',
                 'no file outside catalog/proposals mentions this exact ID',
                 'Link the backing research note (or record the rationale) so review is reproducible offline.')

        ok_online = [online[u].get('ok') for u in dict.fromkeys(uris) if u in online]
        rows.append({
            'id': ident, 'file': file, 'blob_sha': blob, 'kind': kind, 'tier': item.get('tier', ''),
            'name': item.get('name', ''), 'version': version, 'status': item.get('status', ''),
            'billing_class': item.get('billing_class', ''), 'updated_at': updated,
            'id_style': id_style(ident, kind), 'schema_v1': schema_result,
            'provenance_count': len(prov), 'distinct_sources': len(set(uris)),
            'source_hosts': ' '.join(sorted({urlsplit(u).hostname or '' for u in uris})),
            'verification_status_values': ' '.join(f'{k}={v}' for k, v in sorted(statuses.items())),
            'source_classes': ' '.join(f'{k}={v}' for k, v in sorted(classes.items())),
            'version_anchored': 'n/a-dated' if date_versioned or kind == 'cost_policy' else ('yes' if anchored else 'no'),
            'digest_claims': digest_cell,
            'research_refs': ' '.join(refs[:5]) + (f' (+{len(refs) - 5})' if len(refs) > 5 else ''),
            'online_sources': (f'{sum(map(bool, ok_online))}/{len(ok_online)} reachable' if ok_online else 'not-run'),
            'exception_codes': ' '.join(sorted({c for _s, c in codes})),
            'blockers': sum(s == 'blocker' for s, _c in codes),
            'fixes': sum(s == 'fix' for s, _c in codes),
            'reviews': sum(s == 'review' for s, _c in codes),
            'automation_attestation': NOT_ATTESTED,
            **{f: '' for f in REVIEWER_FIELDS},
        })

    # Corpus-level: ID convention -----------------------------------------------
    styles = Counter(r['id_style'] for r in rows)
    if len(styles) > 1:
        exc('review', 'ID-CONVENTION', '', PROPOSALS, 'id styles',
            '; '.join(f'{k}={v}' for k, v in sorted(styles.items())),
            'Decide one ID convention (vNext/intake rule); existing IDs stay valid under v1 until migrated.')

    order = {s: i for i, s in enumerate(SEVERITIES)}
    exceptions.sort(key=lambda e: (order[e['severity']], e['code'], e['file'], e['subject']))
    rows.sort(key=lambda r: r['file'])
    summary = {
        'commit': commit,
        'proposals_tree': git(repo, 'rev-parse', f'{commit}:{PROPOSALS}').decode().strip(),
        'records': len(raw_records),
        'expected_count': expected_count,
        'unique_ids': len(items),
        'schema_v1': dict(Counter(r['schema_v1'] for r in rows)),
        'kinds': dict(sorted(Counter(r['kind'] for r in rows).items())),
        'id_styles': dict(sorted(styles.items())),
        'provenance_entries': sum(r['provenance_count'] for r in rows),
        'verification_status_values': dict(Counter(
            kv for r in rows for kv in r['verification_status_values'].split())),
        'exceptions_by_severity': {s: sum(e['severity'] == s for e in exceptions) for s in SEVERITIES},
        'exceptions_by_code': dict(sorted(Counter(e['code'] for e in exceptions).items())),
        'records_with_blockers': sum(r['blockers'] > 0 for r in rows),
        'records_with_fixes': sum(r['fixes'] > 0 for r in rows),
        'online_checks': 'merged' if source_checks else 'not-run',
        'human_verification_attested': False,
    }
    return rows, exceptions, summary


def to_csv(rows, fields):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


CODE_HELP = {
    'PARSE': 'File does not decode as unambiguous JSON.',
    'COUNT': 'File count at the pinned commit differs from the expected count.',
    'DUP-ID': 'Two files share one ID.',
    'SCHEMA': 'Record fails the frozen contracts/v1 catalog-item schema.',
    'TIER': 'Tier differs from component-registry.json.',
    'FIXTURE-ID': 'Reserved synthetic fixture ID.',
    'REF': 'Spec reference does not resolve to a record of the expected kind.',
    'NO-SOURCE': 'Provenance entry without source_uri.',
    'SRC-UNREACHABLE': 'Cited source did not resolve during the dated online check.',
    'DIGEST-MISMATCH': 'Recorded SHA256 differs from the publisher bytes.',
    'SRC-MOVING': 'Source cites a branch head, unversioned registry document or "latest" view.',
    'VERSION-UNANCHORED': 'No cited locator is fixed to the record version.',
    'DUP-PROVENANCE': 'Identical provenance entry repeated.',
    'PIN-UNAVAILABLE': 'No conventional version-pinned replacement resolved; reviewer must find the tag/commit.',
    'UNVERIFIED': 'Provenance is not verified; needs independent second-person review.',
    'SINGLE-SOURCE': 'Only one distinct source supports the record.',
    'NO-DESCRIPTION': 'Optional description absent.',
    'SRC-SELF': 'Project-authored source (Pick-Your-AI organization).',
    'CHECKED-AFTER-UPDATE': 'A provenance check is newer than updated_at.',
    'DUP-NAME': 'Another record has the same base name.',
    'NO-RESEARCH-REF': 'No repository file outside catalog/proposals mentions the exact ID.',
    'ID-CONVENTION': 'Several ID conventions coexist in the corpus.',
}


def exceptions_markdown(exceptions, summary):
    lines = ['# Record audit exceptions', '',
             f"Generated by `audit.py` from pick-your-ai-research `{summary['commit']}`. "
             'Automated pre-check only; no human verification is recorded or implied.', '',
             '| Severity | Code | Count | Meaning |', '|---|---|---:|---|']
    groups = defaultdict(list)
    for e in exceptions:
        groups[(e['severity'], e['code'])].append(e)
    for (severity, code), items in groups.items():
        lines.append(f'| {severity} | {code} | {len(items)} | {CODE_HELP.get(code, "")} |')
    for (severity, code), items in groups.items():
        if code == 'UNVERIFIED':
            desc = ('Every record' if len(items) == summary['records']
                    else f"{len(items)} of {summary['records']} records")
            lines += ['', f'## {severity} · {code} ({len(items)})', '',
                      f'{desc}. See `worksheet.csv` reviewer columns.']
            continue
        lines += ['', f'## {severity} · {code} ({len(items)})', '']
        for e in items:
            subject = e['subject'].replace('|', '\\|')
            lines.append(f"- `{e['id'] or e['file']}`: {subject}: {e['detail']}. **Action:** {e['suggested_action']}")
    return '\n'.join(lines) + '\n'


def main(argv=None):
    pin = json.loads((HERE / 'pin.json').read_text(encoding='utf-8'))
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--repo', required=True, type=Path, help='pick-your-ai-research git checkout')
    parser.add_argument('--commit', default=pin['commit'])
    parser.add_argument('--expected-count', type=int, default=pin['expected_count'])
    parser.add_argument('--source-checks', type=Path, help='JSON written by check_sources.py')
    parser.add_argument('--skip-schema', action='store_true')
    parser.add_argument('--out', type=Path, default=HERE / 'out')
    args = parser.parse_args(argv)

    if args.commit != pin['commit']:
        print(f"warning: --commit {args.commit} differs from pin.json ({pin['commit']})",
              file=sys.stderr)

    schema_check = None
    if not args.skip_schema:
        try:
            schema_check = make_schema_check(args.repo, args.commit)
        except ImportError:
            parser.error('jsonschema/referencing not importable; install the research '
                         'requirements or pass --skip-schema')
    checks = json.loads(args.source_checks.read_text(encoding='utf-8')) if args.source_checks else None
    rows, exceptions, summary = audit(args.repo, args.commit, schema_check, checks, args.expected_count)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'worksheet.csv').write_text(to_csv(rows, WORKSHEET_FIELDS), encoding='utf-8')
    (args.out / 'exceptions.csv').write_text(to_csv(exceptions, EXCEPTION_FIELDS), encoding='utf-8')
    (args.out / 'EXCEPTIONS.md').write_text(exceptions_markdown(exceptions, summary), encoding='utf-8')
    (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary['exceptions_by_severity']), f"{summary['records']} records")
    return 1 if summary['exceptions_by_severity']['blocker'] else 0


if __name__ == '__main__':
    sys.exit(main())
