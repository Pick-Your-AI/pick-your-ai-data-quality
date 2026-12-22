"""Tests for kind_coverage.py. All trees built here are synthetic test fixtures, not research evidence."""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location('kind_coverage', REPO_ROOT / 'component-coverage' / 'kind_coverage.py')
assert _SPEC is not None and _SPEC.loader is not None
kind_coverage = importlib.util.module_from_spec(_SPEC)
sys.modules['kind_coverage'] = kind_coverage
_SPEC.loader.exec_module(kind_coverage)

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
    (root / kind_coverage.REGISTRY).write_text(json.dumps(registry))
    (root / kind_coverage.SAMPLES).write_text(json.dumps({'items': list(samples)}))
    for name, payload in proposals.items():
        text = payload if isinstance(payload, str) else json.dumps(payload)
        (root / 'catalog/proposals' / name).write_text(text)


def run(root, *extra):
    out, err = io.StringIO(), io.StringIO()
    targets = Path(root) / 'targets.json'
    targets.write_text(json.dumps(TARGETS))
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = kind_coverage.main([str(root), '--targets', str(targets), '--format', 'json', *extra])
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

    def test_malformed_proposals_report_errors_without_crashing(self):
        self.normal_tree(**{
            'no_id.json': {'kind': 'data_source', 'name': 'Missing ID'},
            'empty_id.json': {'id': '   ', 'kind': 'data_source'},
            'bad_kind.json': {'id': 'cat.data_source.bad_kind', 'kind': ['data_source']},
            'bad_spec.json': item('knowledge_base', 'cat.knowledge_base.bad_spec', spec=['not-an-object']),
            'bad_prov.json': {**item('data_source', 'cat.data_source.bad_prov'), 'provenance': 'not-a-list'},
            'bad_uri.json': {**item('data_source', 'cat.data_source.bad_uri'),
                             'provenance': [{'source_uri': 123}]},
        })
        code, report, _ = run(self.root)
        self.assertEqual(code, 1)
        self.assertTrue(any('no_id.json' in e for e in report['errors']))
        self.assertTrue(any('empty_id.json' in e for e in report['errors']))
        self.assertTrue(any('bad_kind.json' in e for e in report['errors']))
        self.assertTrue(any('bad_spec.json' in e and 'spec must be an object' in e for e in report['errors']))
        synthetic_ids = {s['id']: s['reasons'] for s in report['synthetic_in_proposals']}
        self.assertIn('cat.data_source.bad_prov', synthetic_ids)
        self.assertIn('cat.data_source.bad_uri', synthetic_ids)
        self.assertEqual(row(report, 'data_source')['real'], 1)

    def test_non_string_reference_is_reported_as_unresolved(self):
        self.normal_tree(**{
            'kb_obj_ref.json': item(
                'knowledge_base',
                'cat.knowledge_base.obj_ref',
                {'data_source_refs': [{'id': 'cat.data_source.a'}]},
            ),
        })
        code, report, err = run(self.root)
        self.assertEqual(code, 1)
        self.assertEqual(report['unresolved_references'], [{
            'path': 'catalog/proposals/kb_obj_ref.json',
            'field': 'data_source_refs',
            'ref': {'id': 'cat.data_source.a'},
            'expected_kind': 'data_source',
            'found_kind': None,
        }])
        self.assertIn("unresolved data_source_refs {'id': 'cat.data_source.a'}", err)

    def test_schema_without_jsonschema_exits_two(self):
        self.normal_tree()
        targets = Path(self.root) / 'targets.json'
        targets.write_text(json.dumps(TARGETS))
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(sys.modules, {'jsonschema': None}):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = kind_coverage.main([str(self.root), '--targets', str(targets), '--schema'])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), '')
        self.assertIn('--schema requires jsonschema', err.getvalue())


if __name__ == '__main__':
    unittest.main()
