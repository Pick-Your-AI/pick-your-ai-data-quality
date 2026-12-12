#!/usr/bin/env python3
"""Online source observations for the proposal audit (optional, network).

Writes a dated JSON observation file that ``audit.py --source-checks`` merges.
It performs three bounded, read-only checks against public publishers:

1. reachability of every distinct ``source_uri`` and of every version-pinned
   locator ``audit.py`` suggests for a mutable one;
2. for GitHub sources pinned to a commit whose notes record ``Exact source blob
   <sha1>, SHA256 <sha256>``, the raw file's git blob id and SHA256;
3. for PyPI releases whose notes record publisher-archive or archive-member
   SHA256 values, the archive digest against PyPI's published digest and each
   named member's digest, read in memory from the downloaded archive.

Nothing is installed, imported or executed from downloaded archives. A match is
evidence that the recorded bytes still exist; it is not a human verification
of the record's claims. Results are observations dated ``checked_at``.

Usage: python3 check_sources.py --repo /path/to/pick-your-ai-research [--out out/source-checks.json]
"""
import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit  # noqa: E402

USER_AGENT = 'pya-record-audit/1 (read-only source check)'
TIMEOUT = 30
MAX_ARCHIVE = 32 * 1024 * 1024
MEMBER_CLAIM = re.compile(
    r'(?P<path>[A-Za-z0-9_./-]*(?:\.(?:py|toml|md|txt|cfg|json|ya?ml|rst)|METADATA|README))'
    r'(?:[^.;]|\.(?=\d)){0,90}?SHA256\s+(?:is\s+)?(?P<hex>[0-9a-f]{64})')
ARCHIVE_CLAIM = re.compile(r'(?:publisher(?:\'s)?\s+SHA256|SHA256 is|bytes, SHA256)\s+(?P<hex>[0-9a-f]{64})')
BLOB_CLAIM = re.compile(r'source blob (?P<sha1>[0-9a-f]{40})\W+(?:\(\s*)?SHA256 (?P<hex>[0-9a-f]{64})')


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def fetch(uri, *, limit=None, ranged=True):
    headers = {'User-Agent': USER_AGENT}
    if ranged:
        headers['Range'] = 'bytes=0-4095'
    try:
        with urlopen(Request(uri, headers=headers), timeout=TIMEOUT) as response:
            body = response.read(limit + 1 if limit else 4096)
            return response.status, response.geturl(), body, ''
    except HTTPError as error:
        return error.code, uri, b'', error.reason if isinstance(error.reason, str) else ''
    except (URLError, TimeoutError, OSError) as error:
        return None, uri, b'', type(error).__name__ + ': ' + str(getattr(error, 'reason', error))[:120]


def reach(uri):
    status, final, _body, error = fetch(uri)
    if status in (405, 416):  # Some servers refuse ranged GETs; retry plainly.
        status, final, _body, error = fetch(uri, ranged=False)
    return {'uri': uri, 'status': status, 'ok': status is not None and 200 <= status < 400,
            'final_url': final if final != uri else '', 'error': error, 'checked_at': now()}


def git_blob_id(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


def blob_checks(file, ident, prov):
    out = []
    for entry in prov:
        uri, notes = entry.get('source_uri', ''), entry.get('notes', '')
        parts = urlsplit(uri)
        m = re.match(r'/([^/]+)/([^/]+)/blob/([0-9a-f]{40})/(.+)$', parts.path)
        claim = BLOB_CLAIM.search(notes)
        if parts.hostname != 'github.com' or not m or not claim:
            continue
        raw = f'https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}/{m.group(4)}'
        status, _final, body, error = fetch(raw, limit=MAX_ARCHIVE, ranged=False)
        record = {'file': file, 'id': ident, 'uri': uri, 'kind': 'git-blob', 'path': m.group(4),
                  'claimed': claim.group('hex'), 'claimed_blob': claim.group('sha1'), 'checked_at': now()}
        if status != 200:
            record.update(observed='', result='unresolved', detail=f'raw fetch HTTP {status} {error}'.strip())
        else:
            sha, blob = hashlib.sha256(body).hexdigest(), git_blob_id(body)
            good = sha == claim.group('hex') and blob == claim.group('sha1')
            record.update(observed=sha, observed_blob=blob, result='match' if good else 'mismatch',
                          detail='' if good else f'observed sha256 {sha} blob {blob}')
        out.append(record)
    return out


def archive_members(name, data):
    if name.endswith('.whl') or name.endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def member_names(path, members):
    """Archive member names that a note's path refers to (sdists add a top folder)."""
    if path == 'README':
        return sorted(n for n in members if re.fullmatch(r'(?:[^/]+/)?README(?:\.[a-z]+)?', n))
    return sorted(n for n in members if n == path or n.endswith('/' + path))


def member_result(file, ident, uri, path, hexd, members):
    names = member_names(path, members)
    record = {'file': file, 'id': ident, 'uri': uri, 'kind': 'member', 'path': path,
              'claimed': hexd, 'checked_at': now()}
    if any(members[n] == hexd for n in names):
        record.update(observed=hexd, result='match', detail='')
    elif names:
        record.update(observed=members[names[0]], result='mismatch',
                      detail=f'{names[0]} has sha256 {members[names[0]]}')
    else:
        record.update(observed='', result='unresolved', detail='member not found in downloaded archives')
    return record


def pypi_checks(file, ident, item):
    prov = item.get('provenance', [])
    claims = [(e['source_uri'], e.get('notes', '')) for e in prov
              if urlsplit(e.get('source_uri', '')).hostname in {'pypi.org', 'files.pythonhosted.org'}
              and audit.HEX64.search(e.get('notes', ''))]
    if not claims:
        return []
    releases = {}
    for uri, _n in claims:
        m = re.match(r'/(?:pypi|project)/([^/]+)/([^/]+)/', urlsplit(uri).path)
        if m:
            releases[(m.group(1), m.group(2))] = None
    out = []
    published = {}
    for package, version in releases:
        status, _f, body, error = fetch(f'https://pypi.org/pypi/{package}/{version}/json',
                                        limit=MAX_ARCHIVE, ranged=False)
        if status == 200:
            for f in json.loads(body)['urls']:
                published[f['digests']['sha256']] = f
    archives = {}
    for uri, _n in claims:
        if urlsplit(uri).hostname == 'files.pythonhosted.org':
            archives[uri] = None
    for digest, f in published.items():
        if any(digest in n for _u, n in claims):
            archives[f['url']] = None
    members = {}  # member name -> sha256, across the release's downloaded archives
    for uri in archives:
        meta = next((f for f in published.values() if f['url'] == uri), None)
        if meta and meta['size'] > MAX_ARCHIVE:
            continue
        status, _f, body, _error = fetch(uri, limit=MAX_ARCHIVE, ranged=False)
        if status != 200:
            continue
        sha = hashlib.sha256(body).hexdigest()
        if sha not in published:
            out.append({'file': file, 'id': ident, 'uri': uri, 'kind': 'archive', 'path': '',
                        'claimed': '', 'observed': sha, 'result': 'mismatch',
                        'detail': 'downloaded archive digest is not a PyPI-published digest',
                        'checked_at': now()})
            continue
        for name, data in archive_members(Path(urlsplit(uri).path).name, body).items():
            members[name] = hashlib.sha256(data).hexdigest()
    for uri, notes in claims:
        seen = set()
        for m in ARCHIVE_CLAIM.finditer(notes):
            hexd = m.group('hex')
            seen.add(hexd)
            f = published.get(hexd)
            out.append({'file': file, 'id': ident, 'uri': uri, 'kind': 'archive',
                        'path': f['filename'] if f else '', 'claimed': hexd,
                        'observed': hexd if f else '', 'result': 'match' if f else 'mismatch',
                        'detail': '' if f else 'not among the PyPI-published digests for the cited release',
                        'checked_at': now()})
        for m in MEMBER_CLAIM.finditer(notes):
            hexd, path = m.group('hex'), m.group('path').lstrip('./')
            if hexd in seen:
                continue
            seen.add(hexd)
            out.append(member_result(file, ident, uri, path, hexd, members))
    return out


def main(argv=None):
    pin = json.loads((audit.HERE / 'pin.json').read_text(encoding='utf-8'))
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--repo', required=True, type=Path)
    parser.add_argument('--commit', default=pin['commit'])
    parser.add_argument('--out', type=Path, default=audit.HERE / 'out/source-checks.json')
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args(argv)

    records = [(Path(p).name, audit.strict_json(raw)) for p, _sha, raw in audit.load_records(args.repo, args.commit)]
    uris = {}
    for _file, item in records:
        for entry in item.get('provenance', []):
            uri = entry.get('source_uri')
            if uri:
                uris[uri] = None
                for candidate in audit.pin_candidates(uri, str(item.get('version', ''))):
                    uris[candidate] = None
    with ThreadPoolExecutor(args.workers) as pool:
        checks = list(pool.map(reach, sorted(uris)))
        digest_jobs = [pool.submit(blob_checks, f, i.get('id'), i.get('provenance', [])) for f, i in records]
        digest_jobs += [pool.submit(pypi_checks, f, i.get('id'), i) for f, i in records]
        digests = [d for job in digest_jobs for d in job.result()]
    digests.sort(key=lambda d: (d['file'], d['kind'], d['uri'], d['path'], d['claimed']))
    result = {
        'commit': args.commit,
        'generated_at': now(),
        'user_agent': USER_AGENT,
        'note': 'Dated automated observations. Not a human verification; live pages can change after checked_at.',
        'checks': checks,
        'digest_checks': digests,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    bad = [c for c in checks if not c['ok']]
    tally = {r: sum(d['result'] == r for d in digests) for r in ('match', 'mismatch', 'unresolved')}
    print(f'{len(checks)} locators, {len(bad)} not OK; digests {tally}')


if __name__ == '__main__':
    main()
