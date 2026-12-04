"""Audit review text and coverage evidence; semantic and source review stay manual."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from schema import validate


CJK = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')


def normalized(text):
    return ' '.join(text.split())


def main_text_fields(data):
    """Exclude Chinese supplements and source names, which may retain original titles."""
    for key in ('title', 'status'):
        yield key, data[key]
    containers = []
    for chapter in data['chapters']:
        name = chapter['id']
        for key in ('title', 'notes'):
            yield name + '.' + key, chapter[key]
        containers.append((name, chapter))
        for section in chapter.get('sections', []):
            name = section['id']
            for key in ('title', 'english_title', 'body', 'symbols'):
                if key in section:
                    yield name + '.' + key, section[key]
            for index, pair in enumerate(section.get('bilingual', [])):
                yield name + '.bilingual[%d].en' % index, pair['en']
            containers.append((name, section))
    for question in data['questions']:
        name = question['id']
        for key in ('text', 'solution', 'family', 'unique_focus'):
            if key in question:
                yield name + '.' + key, question[key]
        for key, option in question.get('options', {}).items():
            yield name + '.options.' + key, option
        containers.append((name, question))
    for name, container in containers:
        for index, figure in enumerate(container.get('figures', [])):
            for key in ('caption', 'alt'):
                if key in figure:
                    yield name + '.figures[%d].%s' % (index, key), figure[key]


def check_review(data, require_coverage=False, input_dir=None):
    """Return structural findings and the evidence rows needed for human review.

    Passing does not prove that a stem matches its source or that an excerpt
    actually assesses a skill. Those comparisons require reading the materials.
    """
    report = {
        'structural_pass': False,
        'errors': [],
        'warnings': [],
        'manual_review_required': True,
        'manual_checks': [
            'Compare every source question with text and figures: shared context, every subpart, marks, given values, formulas and diagrams must be present before its solution.',
            'Read every coverage row against the actual lesson, prompt and answer. Confirm that the task requires the claimed skill and that the answer demonstrates it; a tag, mention or matching excerpt is insufficient.',
            'Read each chapter continuously and inspect the rendered page. Join repetitive micro-headings; retain headings where they aid navigation. Check English prose, calculations and diagrams.',
        ],
        'coverage': {'target_count': 0, 'mapped_count': 0, 'question_count': 0, 'mapped_question_count': 0, 'review_rows': []},
    }
    try:
        validate(data)
    except ValueError as exc:
        report['errors'].append(str(exc))
        return report

    if data.get('language', 'en') == 'en':
        for name, value in main_text_fields(data):
            if CJK.search(value):
                report['errors'].append(name + ': CJK text in the English main reading path; translate it or move auxiliary Chinese to bilingual.zh / solution_zh')

    for chapter in data['chapters']:
        passages = [(chapter['id'], chapter['notes'])]
        passages.extend((s['id'], s['body']) for s in chapter.get('sections', []))
        for name, text in passages:
            headings = re.findall(r'^\s*#{2,6}\s+\S|^\s*\*\*[^\n]+\*\*\s*$', text, re.M)
            if len(headings) >= 3:
                report['warnings'].append('%s: %d internal headings or standalone bold labels; review whether connected paragraphs would read better' % (name, len(headings)))

    if input_dir is not None:
        containers = list(data['chapters']) + list(data['questions'])
        containers.extend(s for c in data['chapters'] for s in c.get('sections', []))
        for container in containers:
            for figure in container.get('figures', []):
                path = Path(figure['path'])
                if not path.is_absolute():
                    path = Path(input_dir) / path
                if not path.is_file():
                    report['errors'].append('%s: missing figure %s' % (container['id'], figure['path']))

    targets = {}
    for chapter in data['chapters']:
        for lesson in chapter.get('sections') or [chapter]:
            targets[lesson['id']] = lesson['title']
    questions = {q['id']: q for q in data['questions']}
    entries = data.get('coverage', [])
    mapped, mapped_questions, seen = set(), set(), set()
    coverage = report['coverage']
    coverage['target_count'] = len(targets)
    coverage['question_count'] = len(questions)
    for entry in entries:
        q = questions[entry['question_id']]
        label = '%s → %s%s' % (entry['lesson_id'], q['id'], ' (' + entry['subpart'] + ')' if entry.get('subpart') else '')
        identity = (entry['lesson_id'], q['id'], entry.get('subpart', ''))
        if identity in seen:
            report['errors'].append(label + ': duplicate coverage mapping')
        seen.add(identity)
        valid_evidence = True
        for evidence_key, text_key in (('prompt_evidence', 'text'), ('answer_evidence', 'solution')):
            if normalized(entry[evidence_key]) not in normalized(q[text_key]):
                report['errors'].append(label + ': ' + evidence_key + ' is not an excerpt of question.' + text_key)
                valid_evidence = False
        if valid_evidence:
            mapped.add(entry['lesson_id'])
            mapped_questions.add(q['id'])
        coverage['review_rows'].append(dict(entry, lesson_title=targets[entry['lesson_id']], evidence_found=valid_evidence))
    coverage['mapped_count'] = len(mapped)
    coverage['mapped_question_count'] = len(mapped_questions)
    if require_coverage or 'coverage' in data:
        for lesson_id in sorted(set(targets) - mapped):
            report['errors'].append(lesson_id + ': no coverage mapping with matching prompt and answer evidence')
        for question_id in sorted(set(questions) - mapped_questions):
            report['errors'].append(question_id + ': no coverage mapping with matching prompt and answer evidence')
    elif questions:
        report['warnings'].append('Coverage was not supplied. Mock-paper work must use --require-coverage; topic completeness has not been checked.')
    report['structural_pass'] = not report['errors']
    return report


def print_report(report):
    print('Structural checks: ' + ('PASS' if report['structural_pass'] else 'FAIL'))
    for kind in ('errors', 'warnings'):
        for message in report[kind]:
            print(kind[:-1].upper() + ': ' + message)
    coverage = report['coverage']
    print('Coverage evidence: %d/%d topics, %d/%d questions.' % (coverage['mapped_count'], coverage['target_count'], coverage['mapped_question_count'], coverage['question_count']))
    for row in coverage['review_rows']:
        print('\n%s / %s%s: %s' % (row['lesson_id'], row['question_id'], ' (' + row['subpart'] + ')' if row.get('subpart') else '', row['assessed_skill']))
        print('  Prompt: ' + normalized(row['prompt_evidence']))
        print('  Answer: ' + normalized(row['answer_evidence']))
        print('  Rationale: ' + normalized(row['rationale']))
    print('\nManual review is still required; this command does not certify semantic coverage or source-question completeness.')
    for check in report['manual_checks']:
        print('- ' + check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Review JSON, using the builder schema')
    parser.add_argument('--require-coverage', action='store_true', help='Require evidence for every included lesson and question (use for mock papers)')
    parser.add_argument('--json', action='store_true', help='Write the machine-readable report to stdout instead of the reading checklist')
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
        report = check_review(data, args.require_coverage, args.input.resolve().parent)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print_report(report)
    return 0 if report['structural_pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
