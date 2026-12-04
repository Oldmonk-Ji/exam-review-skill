import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from verify_html import inspect_dom


def dom(count=1, body='<div class="qtext"><p>Explain this relation.</p></div>', **changes):
    check = dict(questions=count, katexLoaded=True, katexErrors=0, missingAnswers=[])
    check.update(changes)
    return body + '<div id="selfcheck" hidden>' + json.dumps(check) + '</div>'


class RenderedVerificationTest(unittest.TestCase):
    def test_prose_and_lecture_only_need_no_math(self):
        self.assertTrue(inspect_dom(dom())['ok'])
        self.assertTrue(inspect_dom(dom(0, '<p>A complete lecture.</p>'))['ok'])

    def test_missing_or_empty_question_text_fails(self):
        for body in ('<p>An answer with no question.</p>', '<div class="qtext"> </div>'):
            self.assertFalse(inspect_dom(dom(body=body))['ok'])
        self.assertFalse(inspect_dom(dom(missingAnswers=['Q1']))['ok'])

    def test_math_errors_are_rendered_elements_not_library_strings(self):
        body = '<script>const example="katex-error";</script><div class="qtext">Explain.</div>'
        self.assertTrue(inspect_dom(dom(body=body))['ok'])
        self.assertFalse(inspect_dom(dom(body=body + '<span class="katex-error">bad</span>'))['ok'])

    def test_missing_or_invalid_diagnostics_fails(self):
        for value in ('', '<div id="selfcheck">bad JSON</div>', '<div id="selfcheck">[]</div>'):
            self.assertFalse(inspect_dom(value)['ok'])


if __name__ == '__main__':
    unittest.main()
