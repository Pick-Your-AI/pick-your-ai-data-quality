"""Tests for the offline record audit. Run: python3 -m unittest discover -s record-audit/tests"""
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import audit  # noqa: E402
import check_sources  # noqa: E402

REGISTRY = {'kinds': {'model_provider': {'tier': 'T1'}, 'model': {'tier': 'T1'},
                      'agent_framework': {'tier': 'T4'}, 'accelerator': {'tier': 'T2'}}}


def record(ident, kind='agent_framework', tier='T4', version='1.2.3', sources=None, **extra):
    sources = sources or [f'https://pypi.org/pypi/pkg/{version}/json']
    item = {'schema_version': '1.0.0', 'id': ident, 'kind': kind, 'tier': tier, 'name': ident,
            'version': version, 'status': 'active', 'billing_class': 'free', 'spec': {},
            'description': 'd',
            'provenance': [{'source_uri': s, 'checked_at': '2026-10-16T12:00:00Z',
                            'verification_status': 'unverified', 'notes': 'n'} for s in sources],
            'updated_at': '2026-10-16T12:00:00Z'}
    item.update(extra)
    return item


class Repo:
    """A throwaway git repository holding a synthetic proposal tree."""

    def __init__(self, files, research=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self._git('init', '-q')
        tree = {'contracts/v1/schemas/component-registry.json': json.dumps(REGISTRY)}
        for name, content in files.items():
            tree[f'catalog/proposals/{name}'] = content if isinstance(content, str) else json.dumps(content)
        tree.update(research or {})
        for rel, text in tree.items():
            target = self.path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding='utf-8')
        self._git('add', '-A')
        self._git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 'fixture')
        self.commit = self._git('rev-parse', 'HEAD').strip()

    def _git(self, *args):
        return subprocess.run(['git', '-C', str(self.path), *args], check=True,
                              capture_output=True, text=True).stdout

    def run(self, **kwargs):
        return audit.audit(self.path, self.commit, **kwargs)

    def close(self):
        self.tmp.cleanup()


def codes(exceptions, ident=None):
    return sorted({e['code'] for e in exceptions if ident is None or e['id'] == ident})


class AuditTests(unittest.TestCase):
    def make(self, files, research=None):
        repo = Repo(files, research)
        self.addCleanup(repo.close)
        return repo

    def test_clean_record_only_needs_human_review(self):
        repo = self.make({'a.json': record('agent_framework.alpha')},
                         {'research/note.md': 'agent_framework.alpha backs this'})
        rows, exceptions, summary = repo.run(expected_count=1)
        self.assertEqual(codes(exceptions), ['SINGLE-SOURCE', 'UNVERIFIED'])
        self.assertEqual(rows[0]['research_refs'], 'research/note.md')
        self.assertEqual(rows[0]['version_anchored'], 'yes')
        self.assertEqual(rows[0]['schema_v1'], 'not-run')
        self.assertFalse(summary['human_verification_attested'])

    def test_reviewer_columns_are_never_filled(self):
        repo = self.make({'a.json': record('agent_framework.alpha')})
        rows, _e, _s = repo.run()
        for field in audit.REVIEWER_FIELDS:
            self.assertEqual(rows[0][field], '', field)
        self.assertEqual(rows[0]['automation_attestation'], audit.NOT_ATTESTED)
        header = next(csv.reader(io.StringIO(audit.to_csv(rows, audit.WORKSHEET_FIELDS))))
        self.assertEqual(header, audit.WORKSHEET_FIELDS)

    def test_verified_status_in_source_data_is_reported_not_trusted(self):
        item = record('agent_framework.alpha')
        item['provenance'][0]['verification_status'] = 'verified'
        repo = self.make({'a.json': item})
        rows, exceptions, _s = repo.run()
        self.assertNotIn('UNVERIFIED', codes(exceptions))
        self.assertEqual(rows[0]['verification_status_values'], 'verified=1')
        self.assertEqual(rows[0]['reviewer_1'], '')

    def test_count_mismatch_and_duplicate_id_block(self):
        repo = self.make({'a.json': record('agent_framework.alpha'), 'b.json': record('agent_framework.alpha')})
        _r, exceptions, summary = repo.run(expected_count=124)
        self.assertIn('COUNT', codes(exceptions))
        self.assertIn('DUP-ID', codes(exceptions))
        self.assertEqual(summary['unique_ids'], 1)

    def test_parse_errors_duplicate_keys_and_nonfinite(self):
        repo = self.make({'a.json': '{"id": "x", "id": "y"}', 'b.json': '{"n": NaN}', 'c.json': '[1]'})
        _r, exceptions, _s = repo.run()
        self.assertEqual([e['code'] for e in exceptions if e['severity'] == 'blocker'], ['PARSE'] * 3)

    def test_tier_reference_and_fixture_checks(self):
        model = record('cat.model.m', kind='model', tier='T2', spec={'provider_ref': 'cat.model_provider.none'})
        fixture = record('agent_framework.fixture-demo')
        repo = self.make({'m.json': model, 'f.json': fixture})
        _r, exceptions, _s = repo.run()
        self.assertIn('TIER', codes(exceptions, 'cat.model.m'))
        self.assertIn('REF', codes(exceptions, 'cat.model.m'))
        self.assertIn('FIXTURE-ID', codes(exceptions, 'agent_framework.fixture-demo'))

    def test_reference_resolves_to_right_kind(self):
        provider = record('cat.model_provider.p', kind='model_provider', tier='T1')
        model = record('cat.model.m', kind='model', tier='T1', spec={'provider_ref': 'cat.model_provider.p'})
        repo = self.make({'p.json': provider, 'm.json': model})
        _r, exceptions, _s = repo.run()
        self.assertNotIn('REF', codes(exceptions))

    def test_moving_sources_unanchored_version_and_duplicate_provenance(self):
        item = record('agent_framework.beta', version='2.0.0',
                      sources=['https://pypi.org/pypi/beta/json', 'https://github.com/o/beta/blob/main/README.md'])
        item['provenance'].append(dict(item['provenance'][0]))
        repo = self.make({'b.json': item})
        rows, exceptions, _s = repo.run()
        self.assertEqual(codes(exceptions, 'agent_framework.beta'),
                         ['DUP-PROVENANCE', 'NO-RESEARCH-REF', 'SRC-MOVING', 'UNVERIFIED', 'VERSION-UNANCHORED'])
        self.assertEqual(rows[0]['version_anchored'], 'no')
        actions = [e['suggested_action'] for e in exceptions if e['code'] == 'SRC-MOVING']
        self.assertTrue(any('https://pypi.org/pypi/beta/2.0.0/json' in a for a in actions))

    def test_dated_hardware_versions_are_not_version_anchored(self):
        item = record('nvidia-x', kind='accelerator', tier='T2', version='2026-10-18',
                      sources=['https://www.nvidia.com/en-us/compare/', 'https://docs.nvidia.com/cuda/'])
        repo = self.make({'x.json': item})
        rows, exceptions, _s = repo.run()
        self.assertEqual(rows[0]['version_anchored'], 'n/a-dated')
        self.assertNotIn('VERSION-UNANCHORED', codes(exceptions))

    def test_online_results_merge(self):
        item = record('agent_framework.gamma', version='1.0.0',
                      sources=['https://example.org/gone', 'https://example.org/blocked',
                               'https://github.com/o/gamma/blob/main/README.md'])
        repo = self.make({'g.json': item})
        candidates = audit.pin_candidates('https://github.com/o/gamma/blob/main/README.md', '1.0.0')
        checks = {'checks': [{'uri': 'https://example.org/gone', 'ok': False, 'status': 404, 'checked_at': '2026-12-04'},
                             {'uri': 'https://example.org/blocked', 'ok': False, 'status': 403, 'checked_at': '2026-12-04'},
                             {'uri': candidates[0], 'ok': False, 'status': 404},
                             {'uri': candidates[1], 'ok': True, 'status': 200}]
                  + [{'uri': c, 'ok': False, 'status': 404} for c in candidates[2:]],
                  'digest_checks': [{'file': 'g.json', 'uri': 'https://x', 'result': 'mismatch', 'detail': 'd'},
                                    {'file': 'g.json', 'uri': 'https://y', 'result': 'match', 'detail': ''}]}
        rows, exceptions, _s = repo.run(source_checks=checks)
        unreachable = {e['subject']: e['severity'] for e in exceptions if e['code'] == 'SRC-UNREACHABLE'}
        self.assertEqual(unreachable, {'https://example.org/gone': 'blocker', 'https://example.org/blocked': 'review'})
        self.assertIn('DIGEST-MISMATCH', codes(exceptions))
        self.assertNotIn('PIN-UNAVAILABLE', codes(exceptions))
        moving = [e for e in exceptions if e['code'] == 'SRC-MOVING'][0]
        self.assertIn(candidates[1], moving['suggested_action'])
        self.assertEqual(rows[0]['digest_claims'], 'claimed=0 match=1 mismatch=1')

    def test_pin_unavailable_when_every_candidate_fails(self):
        uri = 'https://registry.npmjs.org/@scope/pkg'
        item = record('agent_framework.delta', version='3.1.0', sources=[uri, 'https://pypi.org/pypi/delta/3.1.0/json'])
        repo = self.make({'d.json': item})
        checks = {'checks': [{'uri': c, 'ok': False, 'status': 404} for c in audit.pin_candidates(uri, '3.1.0')]}
        _r, exceptions, _s = repo.run(source_checks=checks)
        self.assertIn('PIN-UNAVAILABLE', codes(exceptions))

    def test_duplicate_base_names_and_id_convention(self):
        a = record('agent_framework.x-local', name='Server (local)')
        b = record('x-remote', name='Server (remote)')
        repo = self.make({'a.json': a, 'b.json': b})
        _r, exceptions, summary = repo.run()
        self.assertEqual(sum(e['code'] == 'DUP-NAME' for e in exceptions), 2)
        self.assertIn('ID-CONVENTION', codes(exceptions))
        self.assertEqual(summary['id_styles'], {'<kind>.<slug>': 1, '<slug>': 1})

    def test_checked_after_update_and_missing_description(self):
        item = record('agent_framework.eps')
        del item['description']
        item['provenance'][0]['checked_at'] = '2026-10-17T00:00:00Z'
        repo = self.make({'e.json': item})
        _r, exceptions, _s = repo.run()
        self.assertIn('CHECKED-AFTER-UPDATE', codes(exceptions))
        self.assertIn('NO-DESCRIPTION', codes(exceptions))

    def test_warns_when_commit_differs_from_pin(self):
        repo = self.make({'a.json': record('agent_framework.alpha')})
        with tempfile.TemporaryDirectory() as out_dir:
            stderr_buf = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(stderr_buf):
                rc = audit.main(['--repo', str(repo.path), '--commit', repo.commit,
                                 '--expected-count', '1', '--skip-schema', '--out', out_dir])
        self.assertEqual(rc, 0)
        self.assertIn('differs from pin.json', stderr_buf.getvalue())

    def test_exceptions_markdown_unverified_count_wording(self):
        md_all = audit.exceptions_markdown(
            [{'severity': 'review', 'code': 'UNVERIFIED', 'id': 'a', 'file': 'a.json',
              'subject': 's', 'detail': 'd', 'suggested_action': 'act'}],
            {'commit': 'abc', 'records': 1},
        )
        self.assertIn('Every record. See `worksheet.csv` reviewer columns.', md_all)
        md_partial = audit.exceptions_markdown(
            [{'severity': 'review', 'code': 'UNVERIFIED', 'id': 'a', 'file': 'a.json',
              'subject': 's', 'detail': 'd', 'suggested_action': 'act'}],
            {'commit': 'abc', 'records': 3},
        )
        self.assertIn('1 of 3 records. See `worksheet.csv` reviewer columns.', md_partial)


class ClassifierTests(unittest.TestCase):
    def test_classify_source(self):
        cases = {
            'https://github.com/o/r/blob/0123456789abcdef0123456789abcdef01234567/x.py': 'immutable',
            'https://files.pythonhosted.org/packages/aa/bb/p-1.0.tar.gz': 'immutable',
            'https://github.com/o/r/blob/main/README.md': 'moving-pinnable',
            'https://raw.githubusercontent.com/o/r/master/LICENSE': 'moving-pinnable',
            'https://pypi.org/pypi/p/json': 'moving-pinnable',
            'https://pypi.org/pypi/p/1.0/json': 'versioned',
            'https://registry.npmjs.org/@s/p': 'moving-pinnable',
            'https://registry.npmjs.org/p/1.0': 'versioned',
            'https://registry.modelcontextprotocol.io/v0.1/servers/a%2Fb/versions/latest': 'moving-pinnable',
            'https://docs.aws.amazon.com/ec2/latest/x.html': 'live-page',
            'https://github.com/Pick-Your-AI/pick-your-ai-research/blob/main/x.md': 'self-citation',
            'https://github.com/o/r/releases/tag/v1.0': 'versioned',
        }
        for uri, expected in cases.items():
            self.assertEqual(audit.classify_source(uri, '1.0')[0], expected, uri)

    def test_pin_candidates(self):
        self.assertEqual(audit.pin_candidates('https://registry.npmjs.org/@s/p', '1.0'),
                         ['https://registry.npmjs.org/@s/p/1.0'])
        got = audit.pin_candidates('https://github.com/o/r/blob/main/README.md', '1.0')
        self.assertEqual(got, ['https://github.com/o/r/blob/v1.0/README.md', 'https://github.com/o/r/blob/1.0/README.md',
                               'https://github.com/o/r/blob/r@1.0/README.md', 'https://github.com/o/r/blob/r==1.0/README.md'])
        self.assertEqual(audit.pin_candidates('https://pypi.org/pypi/p/1.0/json', '1.0'), [])

    def test_id_style(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', DeprecationWarning)
            self.assertEqual(audit.id_style('cat.model.x', 'model'), 'cat.<kind>.<slug>')
            self.assertEqual(audit.id_style('tool.x', 'tool'), '<kind>.<slug>')
            self.assertEqual(audit.id_style('evaluation-x', 'evaluation_suite'), 'evaluation-<slug>')
            self.assertEqual(audit.id_style('nvidia-x', 'accelerator'), '<slug>')
        self.assertEqual([w for w in caught if issubclass(w.category, DeprecationWarning)], [])


class DigestTests(unittest.TestCase):
    def test_member_matching_handles_sdist_prefix_and_readme(self):
        members = {'pkg-1.0/README.md': 'a' * 64, 'pkg-1.0/src/m.py': 'b' * 64}
        self.assertEqual(check_sources.member_result('f', 'i', 'u', 'src/m.py', 'b' * 64, members)['result'], 'match')
        self.assertEqual(check_sources.member_result('f', 'i', 'u', 'README', 'a' * 64, members)['result'], 'match')
        bad = check_sources.member_result('f', 'i', 'u', 'src/m.py', 'c' * 64, members)
        self.assertEqual((bad['result'], bad['observed']), ('mismatch', 'b' * 64))
        self.assertEqual(check_sources.member_result('f', 'i', 'u', 'nope.py', 'c' * 64, members)['result'], 'unresolved')

    def test_claim_patterns(self):
        note = ('Its 10-byte download matched publisher SHA256 ' + '1' * 64 + '. archive pyproject.toml declares '
                'version 4.3.0 and license X (SHA256 ' + '2' * 64 + '); Exact source blob ' + '3' * 40 + ', SHA256 ' + '4' * 64)
        self.assertEqual([m.group('hex') for m in check_sources.ARCHIVE_CLAIM.finditer(note)], ['1' * 64])
        self.assertIn(('pyproject.toml', '2' * 64),
                      [(m.group('path'), m.group('hex')) for m in check_sources.MEMBER_CLAIM.finditer(note)])
        blob = check_sources.BLOB_CLAIM.search(note)
        self.assertEqual((blob.group('sha1'), blob.group('hex')), ('3' * 40, '4' * 64))

    def test_git_blob_id(self):
        self.assertEqual(check_sources.git_blob_id(b''), 'e69de29bb2d1d6434b8b29ae775ad8c2e48c5391')


@unittest.skipUnless(os.environ.get('PYA_RESEARCH_REPO'), 'set PYA_RESEARCH_REPO to a pick-your-ai-research checkout')
class ReproductionTest(unittest.TestCase):
    """The committed outputs regenerate byte-for-byte from the pinned commit."""

    def test_committed_outputs_reproduce(self):
        try:
            import jsonschema  # noqa: F401
        except ImportError:
            self.skipTest('jsonschema not importable')
        with tempfile.TemporaryDirectory() as tmp:
            audit.main(['--repo', os.environ['PYA_RESEARCH_REPO'], '--out', tmp,
                        '--source-checks', str(HERE / 'out/source-checks.json')])
            for name in ('worksheet.csv', 'exceptions.csv', 'summary.json', 'EXCEPTIONS.md'):
                self.assertEqual((Path(tmp) / name).read_text(encoding='utf-8'),
                                 (HERE / 'out' / name).read_text(encoding='utf-8'), name)


if __name__ == '__main__':
    unittest.main()
