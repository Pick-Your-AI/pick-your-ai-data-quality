"""Tests for coverage.py. All trees built here are synthetic test fixtures, not research evidence."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import coverage  # noqa: E402

KINDS = {'data_source': 'T3', 'knowledge_base': 'T3', 'fine_tuned_model': 'T5', 'model': 'T1'}
TARGETS = {'default_minimum': 1, 'documented_gaps': {
    'fine_tuned_model': {'reason': 'blocked upstream', 'allows_zero': True},
    'model': {'reason': 'partial', 'allows_zero': False}}}


def item(kind, ident, spec=None, uri='https://publisher.org/doc', name='Real thing'):
    return {'schema_version': '1.0.0', 'id': ident, 'kind': kind, 'tier': KINDS[kind], 'name': name, 'version': '1',
            'status': 'active', 'billing_class': 'free', 'spec': spec or {},
            'provenance': [{'source_uri': uri, 'checked_at': '2026-12-04T00:00:00Z', 'verification_status': 'unverified'}],
            'updated_at': '2026-12-04T00:00:00Z'}


def build(root, proposals, samples=()):
    (root / 'catalog/proposals').mkdir(parents=True)
    (root / 'contracts/v1/schemas').mkdir(parents=True)
    (root / 'contracts/v1/examples').mkdir(parents=True)
    registry = {'kinds': {k: {'tier': t} for k, t in KINDS.items()}}
    (root / coverage.REGISTRY).write_text(json.dumps(registry))
    (root / coverage.SAMPLES).write_text(json.dumps({'items': list(samples)}))
    for name, payload in proposals.items():
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (root / 'catalog/proposals' / name).write_text(text)


def run(root, *extra):
    out, err = io.StringIO(), io.StringIO()
    targets = Path(root) / 'targets.json'
    targets.write_text(json.dumps(TARGETS))
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = coverage.main([str(root), '--targets', str(targets), '--format', 'json', *extra])
    return code, json.loads(out.getvalue()), err.getvalue()


def row(report, kind):
    return next(r for r in report['kinds'] if r['kind'] == kind)


class CoverageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def normal_tree(self, **extra):
        proposals = {
            'ds.json': item('data_source', 'cat.data_source.a', {'source_type': 'file'}),
            'kb.json': item('knowledge_base', 'cat.knowledge_base.a', {'data_source_refs': ['cat.data_source.a']}),
            'm.json': item('model', 'cat.model.a'),
        }
        proposals.update(extra)
        samples = [item('data_source', 'cat.data_source.fixture', name='FICTIONAL Data Source', uri=None)]
        build(self.root, proposals, samples)

    def test_normal_path_counts_real_and_separates_samples(self):
        self.normal_tree()
        code, report, err = run(self.root)
        self.assertEqual(code, 0, err)
        self.assertEqual((row(report, 'data_source')['real'], row(report, 'data_source')['samples']), (1, 1))
        self.assertEqual(row(report, 'knowledge_base')['state'], 'met')
        self.assertEqual(row(report, 'fine_tuned_model')['state'], 'documented_gap')
        self.assertEqual(report['unresolved_references'], [])

    def test_fixture_and_example_domain_in_proposals_fail(self):
        self.normal_tree(**{
            'fx.json': item('data_source', 'cat.data_source.fixture'),
            'ex.json': item('data_source', 'cat.data_source.b', uri='https://docs.example.com/x'),
            'fic.json': item('data_source', 'cat.data_source.c', name='FICTIONAL Source'),
        })
        code, report, err = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(len(report['synthetic_in_proposals']), 3)
        self.assertEqual(row(report, 'data_source')['real'], 1)  # flagged items are not counted
        self.assertIn('reserved example host docs.example.com', err)

    def test_unresolved_and_wrong_kind_references_fail(self):
        self.normal_tree(**{
            'kb2.json': item('knowledge_base', 'cat.knowledge_base.b', {'data_source_refs': ['cat.data_source.missing']}),
            'kb3.json': item('knowledge_base', 'cat.knowledge_base.c', {'data_source_refs': ['cat.model.a']}),
        })
        code, report, _ = run(self.root)
        self.assertEqual(code, 1)
        found = {(u['ref'], u['found_kind']) for u in report['unresolved_references']}
        self.assertEqual(found, {('cat.data_source.missing', None), ('cat.model.a', 'model')})

    def test_gap_without_allows_zero_does_not_hide_missing_kind(self):
        build(self.root, {'ds.json': item('data_source', 'cat.data_source.a')})
        code, report, err = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(row(report, 'model')['state'], 'missing')
        self.assertEqual(row(report, 'fine_tuned_model')['state'], 'documented_gap')
        self.assertIn('kind model has no real proposals', err)
        self.assertNotIn('fine_tuned_model', err)

    def test_strict_fails_on_documented_gaps(self):
        self.normal_tree()
        code, _, err = run(self.root, '--strict')
        self.assertEqual(code, 1)
        self.assertIn('fine_tuned_model below target', err)

    def test_duplicate_keys_and_ids_are_errors(self):
        self.normal_tree(**{
            'dup.json': '{"kind": "data_source", "kind": "model"}',
            'm2.json': item('model', 'cat.model.a'),
        })
        code, report, _ = run(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(any('duplicate key' in e for e in report['errors']))
        self.assertTrue(any('duplicate id cat.model.a' in e for e in report['errors']))

    def test_reads_git_ref_without_checkout(self):
        self.normal_tree()
        git = ['git', '-C', str(self.root), '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run(git[:3] + ['init', '-q'], check=True)
        subprocess.run(git + ['add', 'catalog', 'contracts'], check=True)
        subprocess.run(git + ['commit', '-qm', 'fixture'], check=True)
        sha = subprocess.run(git[:3] + ['rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
        (self.root / 'catalog/proposals/ds.json').unlink()  # working tree change must not affect --ref
        code, report, err = run(self.root, '--ref', sha)
        self.assertEqual(code, 0, err)
        self.assertEqual(report['source'], sha)
        self.assertEqual(row(report, 'data_source')['real'], 1)


if __name__ == '__main__':
    unittest.main()
