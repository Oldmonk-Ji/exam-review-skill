import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tools'))
from schema import validate
from check_review import check_review


def fixture():
    return json.loads((ROOT / 'tests/fixtures/editorial.json').read_text(encoding='utf-8'))


class ReviewQualityTest(unittest.TestCase):
    def test_complete_evidence_is_structural_not_semantic_certification(self):
        data = fixture()
        report = check_review(data, require_coverage=True)
        self.assertTrue(report['structural_pass'], report['errors'])
        self.assertTrue(report['manual_review_required'])
        self.assertEqual(report['coverage']['mapped_count'], 2)
        self.assertEqual(report['coverage']['mapped_question_count'], 1)
        # Q1 legitimately assesses a section in another chapter.
        self.assertNotEqual(data['questions'][0]['chapter'], data['chapters'][1]['id'])
        self.assertEqual(report['coverage']['review_rows'][1]['lesson_title'], 'Interpret efficiency')

    def test_empty_stem_and_solution_are_rejected(self):
        for field in ('text', 'solution'):
            data = fixture()
            data['questions'][0][field] = ' \n '
            self.assertFalse(check_review(data)['structural_pass'])
        # A nonempty abbreviated stem cannot be compared with unseen source
        # material automatically; evidence and a source review are still needed.
        data = fixture()
        data['questions'][0]['text'] = 'Calculate the efficiency.'
        self.assertFalse(check_review(data, True)['structural_pass'])

    def test_tags_without_evidence_cannot_claim_coverage(self):
        data = fixture()
        data['coverage'][0] = {'lesson_id': 'input-power', 'question_id': 'Q1'}
        self.assertFalse(check_review(data, True)['structural_pass'])
        for field in ('assessed_skill', 'prompt_evidence', 'answer_evidence', 'rationale'):
            data = fixture()
            data['coverage'][0][field] = ''
            self.assertFalse(check_review(data, True)['structural_pass'])
        for field in ('prompt_evidence', 'answer_evidence'):
            data = fixture()
            data['coverage'][0][field] = 'This sentence does not occur in the question or answer.'
            report = check_review(data, True)
            self.assertFalse(report['structural_pass'])
            self.assertEqual(report['coverage']['mapped_count'], 1)

    def test_coverage_omissions_duplicates_and_broken_references(self):
        mutations = [
            lambda d: d.pop('coverage'),
            lambda d: d.update(coverage=[]),
            lambda d: d['coverage'].pop(),
            lambda d: d['coverage'].append(copy.deepcopy(d['coverage'][0])),
            lambda d: d['coverage'][0].update(lesson_id='missing'),
            lambda d: d['coverage'][0].update(question_id='missing'),
            lambda d: d['questions'].append(dict(d['questions'][0], id='Q2')),
        ]
        for mutate in mutations:
            data = fixture()
            mutate(data)
            self.assertFalse(check_review(data, True)['structural_pass'])

    def test_all_sections_cannot_be_replaced_by_one_chapter_tag(self):
        data = fixture()
        data['coverage'][0]['lesson_id'] = 'electricity'
        self.assertFalse(check_review(data, True)['structural_pass'])
        # A chapter without sections is itself an auditable target.
        data = fixture()
        data['chapters'][1].pop('sections')
        data['coverage'][1]['lesson_id'] = 'energy'
        self.assertTrue(check_review(data, True)['structural_pass'])

    def test_whitespace_normalization_preserves_exact_evidence(self):
        data = fixture()
        data['coverage'][0]['prompt_evidence'] = 'Calculate the electrical\n input power and state its unit.'
        self.assertTrue(check_review(data, True)['structural_pass'])
        data['coverage'][0]['prompt_evidence'] = data['coverage'][0]['prompt_evidence'].lower()
        self.assertFalse(check_review(data, True)['structural_pass'])

    def test_english_default_and_explicit_chinese_override(self):
        data = fixture()
        self.assertTrue(check_review(data)['structural_pass'])
        data['questions'][0]['solution'] += '\n这里应为英文。'
        self.assertFalse(check_review(data)['structural_pass'])
        data['language'] = 'zh-CN'
        self.assertTrue(check_review(data)['structural_pass'])
        data['language'] = 'fr'
        with self.assertRaises(ValueError):
            validate(data)

    def test_figures_and_supplements(self):
        data = fixture()
        data['questions'][0]['figures'] = [{'path': 'circuit.svg', 'caption': 'A synthetic circuit', 'alt': 'A voltage source connected to a load'}]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(check_review(data, input_dir=tmp)['structural_pass'])
            (Path(tmp) / 'circuit.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
            self.assertTrue(check_review(data, input_dir=tmp)['structural_pass'])
        data['questions'][0]['solution_zh'] = 7
        with self.assertRaises(ValueError):
            validate(data)

    def test_heading_density_warns_without_rejecting_content(self):
        data = fixture()
        data['chapters'][0]['sections'][0]['body'] = '## Model\nA model.\n\n## Method\nA method.\n\n## Result\nA result.'
        report = check_review(data)
        self.assertTrue(report['structural_pass'])
        self.assertTrue(report['warnings'])

    def test_cli_json_and_legacy_fixtures(self):
        cmd = [sys.executable, '-O', str(ROOT / 'tools/check_review.py')]
        run = subprocess.run(cmd + [str(ROOT / 'tests/fixtures/editorial.json'), '--require-coverage', '--json'], cwd='/', capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertTrue(report['manual_review_required'])
        for name in ('mixed', 'reveal', 'notes'):
            validate(json.loads((ROOT / 'tests/fixtures' / (name + '.json')).read_text(encoding='utf-8')))
        with tempfile.TemporaryDirectory() as tmp:
            data = fixture()
            data['coverage'] = []
            path = Path(tmp) / 'input.json'
            path.write_text(json.dumps(data), encoding='utf-8')
            failed = subprocess.run(cmd + [str(path), '--require-coverage', '--json'], capture_output=True, text=True)
            self.assertEqual(failed.returncode, 1)
            self.assertFalse(json.loads(failed.stdout)['structural_pass'])


if __name__ == '__main__':
    unittest.main()
