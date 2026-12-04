"""Regression checks for readable, English-first exam material."""
from html.parser import HTMLParser
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from build_review import build


def fixture():
    return {
        'title': 'Motion review', 'status': 'Synthetic teaching example',
        'sidebar': True, 'exam_minutes': 2,
        'chapters': [{'id': 'motion', 'title': 'Motion', 'source': 'Synthetic',
                      'notes': 'Distance follows from speed and elapsed time.',
                      'sections': [{'id': 'distance', 'title': 'Distance calculation',
                                    'body': '$$s=vt$$',
                                    'bilingual': [{'en': 'Use consistent units before substitution.',
                                                   'zh': '代入前统一单位。'}]}]}],
        'questions': [{'id': 'Q1', 'chapter': 'motion', 'lesson_id': 'distance',
                       'type': 'reveal', 'points': 25, 'difficulty': '基础',
                       'text': 'A trolley moves at 2 m/s for 3 s. Ignore acceleration.\n\n'
                               '(a) Calculate its distance. [10 marks]\n\n'
                               '(b) Explain the assumption. [15 marks]',
                       'solution': '(a) The distance is $2(3)=6$ m.\n\n'
                                   '(b) Constant speed is required throughout the interval.',
                       'solution_zh': '速度乘以时间得到距离。', 'source': 'Original practice'}]
    }


class VisibleText(HTMLParser):
    """Approximate default text visibility, sufficient for language assertions."""
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.stack = []
        self.text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        hidden = tag in ('script', 'style', 'details') or 'hidden' in attrs
        if tag not in ('meta', 'input', 'img', 'br', 'hr', 'link'):
            self.stack.append((tag, hidden))
            self.hidden += hidden

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1][0] == tag:
            self.hidden -= self.stack.pop()[1]

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


class EditorialRenderTest(unittest.TestCase):
    def test_default_english_and_explicit_chinese_ui(self):
        data = fixture()
        doc = build(data)
        self.assertIn('<html lang="en">', doc)
        self.assertIn('Show worked answer', doc)
        self.assertIn('Theme: auto', doc)
        self.assertIn('data-difficulty="基础"', doc)
        self.assertIn('value="基础">Basic</option>', doc)
        parsed = VisibleText()
        parsed.feed(doc)
        self.assertIsNone(re.search(r'[\u4e00-\u9fff]', ''.join(parsed.text)))
        data['language'] = 'zh-CN'
        chinese = build(data)
        self.assertIn('<html lang="zh-CN">', chinese)
        self.assertIn('点击显示答案解析', chinese)
        self.assertIn('<p lang="zh-CN"><strong', chinese)

    def test_complete_stem_before_solution_and_chinese_support(self):
        doc = build(fixture())
        question = doc.split('class="q" id="Q1"', 1)[1].split('</section>', 1)[0]
        stem, answer = question.split('<div class="sol hidden">', 1)
        self.assertIn('A trolley moves at 2 m/s for 3 s. Ignore acceleration.', stem)
        self.assertIn('(a) Calculate its distance. [10 marks]', stem)
        self.assertIn('(b) Explain the assumption. [15 marks]', stem)
        self.assertIn('Constant speed is required', answer)
        self.assertIn('<details class="language-support">', answer)
        self.assertIn('速度乘以时间得到距离。', answer)

    def test_topic_anchor_and_math_survive_prose_layout(self):
        doc = build(fixture())
        lesson = doc.split('<article class="chapter-notes lesson" id="distance">', 1)[1].split('</article>', 1)[0]
        self.assertNotIn('<h3', lesson)
        self.assertIn('<p lang="en"><strong class="lesson-title">Distance calculation.</strong> Use consistent units', lesson)
        self.assertIn('$$s=vt$$', lesson)
        self.assertIn('href="#distance"', doc)
        self.assertIn('section[id],.q[id]{scroll-margin-top:130px}', doc)
        self.assertIn('section[id],.q[id]{scroll-margin-top:16px}', doc)

    def test_title_precedes_display_formula_and_later_paragraph(self):
        data = fixture()
        section = data['chapters'][0]['sections'][0]
        section.pop('bilingual')
        section['body'] = '$$s=vt$$\n\nUse constant speed over the interval.'
        doc = build(data)
        lesson = doc.split('<article class="chapter-notes lesson" id="distance">', 1)[1].split('</article>', 1)[0]
        self.assertTrue(lesson.startswith('<p><strong class="lesson-title">Distance calculation.</strong> </p>'))
        self.assertLess(lesson.index('Distance calculation.'), lesson.index('$$s=vt$$'))
        self.assertIn('<p>Use constant speed over the interval.</p>', lesson)
        self.assertNotIn('<h3', lesson)

    def test_question_figure_is_part_of_stem_not_hidden_lecture(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'track.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>', encoding='utf-8')
            data = fixture()
            data['questions'][0]['figures'] = [{'path': 'track.svg', 'caption': 'Track <A>', 'alt': 'Track and travel direction'}]
            doc = build(data, root)
            stem = doc.split('<div class="qtext">', 1)[1].split('<textarea', 1)[0]
            self.assertIn('class="question-figure"', stem)
            self.assertNotIn('class="lecture-figure"', stem)
            self.assertIn('data:image/svg+xml;base64,', stem)
            self.assertIn('Track &lt;A&gt;', stem)
            self.assertIn('alt="Track and travel direction"', stem)
            self.assertNotIn('.exam-active .question-figure', doc)

    def test_objective_question_keeps_all_options_before_answer(self):
        data = fixture()
        q = data['questions'][0]
        q.update(type='mcq', text='Which assumption permits $s=vt$?',
                 options={'A': 'Constant speed', 'B': 'Constant acceleration'}, answer='A')
        doc = build(data)
        question = doc.split('class="q" id="Q1"', 1)[1].split('<div class="sol hidden">', 1)[0]
        self.assertIn('Which assumption permits', question)
        self.assertIn('data-opt="A"', question)
        self.assertIn('Constant acceleration', question)


if __name__ == '__main__':
    unittest.main()
