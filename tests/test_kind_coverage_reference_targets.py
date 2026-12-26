"""Offline regression tests for eligible catalog reference targets."""
import tempfile
import unittest
from pathlib import Path

try:
    from tests.test_kind_coverage import build, item, row, run
except ModuleNotFoundError:
    from test_kind_coverage import build, item, row, run


class ReferenceTargetTest(unittest.TestCase):
    def test_reference_to_excluded_fixture_is_unresolved(self):
        real_id = 'cat.data_source.a'
        fixture_id = 'cat.data_source.fixture'
        proposals = {
            'ds.json': item('data_source', real_id, {'source_type': 'file'}),
            'fixture.json': item('data_source', fixture_id),
            'kb.json': item('knowledge_base', 'cat.knowledge_base.a',
                            {'data_source_refs': [real_id, fixture_id]}),
            'm.json': item('model', 'cat.model.a'),
        }
        samples = [item('data_source', fixture_id, name='FICTIONAL Data Source', uri=None)]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            build(root, proposals, samples)
            code, report, err = run(root)

        self.assertEqual(code, 1)
        source = row(report, 'data_source')
        self.assertEqual((source['real_ids'], source['samples']), ([real_id], 1))
        self.assertEqual([entry['id'] for entry in report['synthetic_in_proposals']], [fixture_id])
        self.assertEqual(report['unresolved_references'], [{
            'path': 'catalog/proposals/kb.json',
            'field': 'data_source_refs',
            'ref': fixture_id,
            'expected_kind': 'data_source',
            'found_kind': None,
        }])
        self.assertIn(f'unresolved data_source_refs {fixture_id}', err)
