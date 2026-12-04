"""Build a course-neutral single-file review using the upstream offline renderer."""
import hashlib
import html
import json
import re
import base64
import argparse
from schema import validate
from pathlib import Path
import review_base as base


def label(en, zh, language):
    return zh if language == 'zh-CN' else en


def difficulty_label(value, language):
    names = {'基础': ('Basic', '基础'), '进阶': ('Advanced', '进阶'),
             '综合': ('Integrated', '综合'), 'basic': ('Basic', '基础'),
             'advanced': ('Advanced', '进阶'), 'integrated': ('Integrated', '综合')}
    return label(*names[value], language) if value in names else value


def render_question(q, input_dir=None, language='en'):
    """Keep the complete stem, all options and required figures before its answer."""
    typ = q['type']
    attr = html.escape
    ui = lambda en, zh: label(en, zh, language)
    out = ['<div class="q" id="%s" data-id="%s" data-sec="%s" data-type="%s" data-answer="%s" data-difficulty="%s">' %
           (attr(q['id']), attr(q['id']), attr(q['chapter']), typ, attr(q.get('answer', '')), attr(q.get('difficulty', '')))]
    kind = {'mcq': ui('Multiple choice', '选择题'), 'tf': ui('True / false', '判断题'),
            'reveal': ui('Written response', '计算 / 简答')}[typ]
    metadata = [difficulty_label(q.get('difficulty', ''), language), q.get('family', ''),
                str(q.get('points', 1)) + ui(' marks', '分')]
    out.append('<div class="q-top"><span class="tag tag-%s">%s</span><strong>%s</strong><span>%s</span><button class="bookmark">%s</button></div>' %
               (typ, kind, attr(q['id']), attr(' · '.join(v for v in metadata if v)), ui('Bookmark / retry', '收藏 / 待重做')))
    figures = ''.join(render_figure(f, input_dir, 'question-figure') for f in q.get('figures', []))
    out.append('<div class="qtext">%s%s</div>' % (base.blocks(q['text']), figures))
    options = q.get('options', {}) if typ == 'mcq' else ({'T': 'True', 'F': 'False'} if typ == 'tf' else {})
    if options:
        out.append('<div class="opts">')
        for key, value in options.items():
            out.append('<button class="opt" data-opt="%s"><span class="ol">%s</span><span class="ot">%s</span></button>' % (attr(key), attr(key), base.inline(value)))
        out.append('</div>')
    else:
        out.append('<textarea class="attempt" placeholder="%s" aria-label="%s"></textarea>' %
                   (ui('Write your reasoning before viewing the answer. Saved on this device.', '先写推导、计算或作答，再查看解析；内容仅保存在本机。'),
                    attr(q['id'] + ui(' response', ' 作答'))))
        out.append('<button class="rev-btn">%s</button>' % ui('Show worked answer ▾', '点击显示答案解析 ▾'))
    support = ''
    if q.get('solution_zh'):
        support = '<details class="language-support"><summary>%s</summary><div lang="zh-CN">%s</div></details>' % (ui('Chinese explanation', '中文解释'), base.blocks(q['solution_zh']))
    out.append('<div class="sol hidden"><div class="sol-body">%s</div>%s</div>' % (base.blocks(q['solution']), support))
    out.append('<p class="source">%s%s</p></div>' % (ui('Source: ', '来源：'), attr(q['source'])))
    return '\n'.join(out)


def render_figure(figure, input_dir, css_class='lecture-figure'):
    path = Path(figure['path'])
    if not path.is_absolute():
        if input_dir is None:
            raise ValueError('Relative figure paths require input_dir')
        path = Path(input_dir) / path
    encoded = base64.b64encode(path.read_bytes()).decode('ascii')
    mime = {'.svg':'image/svg+xml','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.gif':'image/gif','.webp':'image/webp'}[path.suffix.lower()]
    caption = html.escape(figure['caption'])
    alt = html.escape(figure.get('alt', figure['caption']))
    return '<figure class="%s"><img src="data:%s;base64,%s" alt="%s"><figcaption>%s</figcaption></figure>' % (css_class, mime, encoded, alt, caption)


def section_title(section, language):
    if language == 'en':
        return section.get('english_title') or section['title']
    return section['title']


def render_lesson(section, input_dir, language):
    ui = lambda en, zh: label(en, zh, language)
    paragraphs = []
    for pair in section.get('bilingual', []):
        primary, secondary = ('zh', 'en') if language == 'zh-CN' else ('en', 'zh')
        tags = {'zh': 'zh-CN', 'en': 'en'}
        paragraphs.append('<p lang="%s">%s</p>' % (tags[primary], base.inline(pair[primary])))
        paragraphs.append('<details class="language-support"><summary>%s</summary><p lang="%s">%s</p></details>' %
                          (ui('Chinese explanation', 'English explanation'), tags[secondary], base.inline(pair[secondary])))
    if section.get('symbols'):
        paragraphs.append('<div class="notation">%s</div>' % base.blocks(section['symbols']))
    paragraphs.append(base.blocks(section['body']))
    content = ''.join(paragraphs)
    title = html.escape(section_title(section, language))
    title += '' if title.endswith(('.', '?', '!', '。', '？', '！')) else ui('.', '。')
    lead = '<strong class="lesson-title">%s</strong> ' % title
    # The topic remains an anchor and index entry without adding a heading per paragraph.
    if re.match(r'<p(?:\s[^>]*)?>(?!\s*<span class="mb">)', content):
        content = re.sub(r'^(<p(?:\s[^>]*)?>)', lambda m: m[1] + lead, content, count=1)
    else:
        content = '<p>' + lead + '</p>' + content
    content += ''.join(render_figure(f, input_dir) for f in section.get('figures', []))
    if section.get('pages'):
        content += '<p class="source">%s%s</p>' % (ui('Source: ', '对应讲义：'), html.escape(section['pages']))
    return '<article class="chapter-notes lesson" id="%s">%s</article>' % (html.escape(section['id']), content)


def build(data, input_dir=None):
    """Build HTML. Text is authored in the requested language, never auto-translated."""
    validate(data)
    language = data.get('language', 'en')
    ui = lambda en, zh: label(en, zh, language)
    chapters, questions = data['chapters'], data['questions']
    question_chapters = {q['chapter'] for q in questions}
    title = html.escape(data['title'])
    body = ['<header class="hero"><div class="hero-inner"><div><h1>%s</h1><div class="sub">%s</div></div><button id="theme-btn">%s</button><div class="prog"><span id="head-progress"></span><div class="bar" id="head-bar"><i></i></div></div></div></header><main>' % (title, html.escape(data['status']), ui('Theme: auto', '主题:自动'))]
    has_sections = any(c.get('sections') for c in chapters)
    if data.get('sidebar'):
        body[0] = body[0][:-len('<main>')]
        contents = ui('Contents', '章节导航')
        body.append('<div class="review-layout"><aside class="side-shell"><button id="side-toggle" aria-controls="chapter-sidebar" aria-expanded="false">%s ▾</button><nav class="side" id="chapter-sidebar" aria-label="%s"><div class="side-title">%s</div><p class="side-hint">%s</p>' % (contents, contents, contents, ui('Progress tracks answers viewed, not mastery.', '进度为已查看解析，非掌握程度')))
        for c in chapters:
            body.append('<div class="side-group"><a class="side-item" data-ch="%s" href="#%s"><span class="side-t">%s</span><span class="side-n">0/0</span><span class="side-b"><i></i></span></a>' % (c['id'], c['id'], html.escape(c['title'])))
            if c.get('sections'):
                body.append('<details class="side-sections"><summary>%s</summary>' % ui('Topics', '小节目录'))
                for section in c['sections']:
                    body.append('<a href="#%s">%s</a>' % (html.escape(section['id']), html.escape(section_title(section, language))))
                body.append('</details>')
            if c['id'] in question_chapters:
                body.append('<a class="side-practice" href="#practice-%s">%s →</a>' % (c['id'], ui('Practice', '本部分练习')))
            body.append('</div>')
        if has_sections:
            body.append('<a class="side-back" href="#learning-index">%s ↑</a>' % ui('Topic index', '讲解目录'))
        body.append('</nav></aside><main>')
    else:
        body.append('<nav>' + ' · '.join('<a href="#%s">%s</a>' % (c['id'], html.escape(c['title'])) for c in chapters) + '</nav>')
    if has_sections:
        body.append('<section class="chapter learning-index" id="learning-index"><details%s><summary>%s</summary>' % ('' if data.get('collapse_index', True) else ' open', ui('Topic index', '讲解目录')))
        for c in chapters:
            body.append('<details><summary>%s</summary><ul>' % html.escape(c['title']))
            for section in c.get('sections', []):
                body.append('<li><a href="#%s">%s</a></li>' % (html.escape(section['id']), html.escape(section_title(section, language))))
            if c['id'] in question_chapters:
                body.append('<li><a href="#practice-%s">%s →</a></li>' % (c['id'], ui('Practice', '本部分练习')))
            body.append('</ul></details>')
        body.append('</details></section>')
    if questions:
        difficulties = sorted({q['difficulty'] for q in questions if q.get('difficulty')})
        difficulty_options = ''.join('<option value="%s">%s</option>' % (html.escape(d), html.escape(difficulty_label(d, language))) for d in difficulties)
        body.append('<section class="chapter controls"><label>%s <input id="search" placeholder="%s"></label><label>%s <select id="difficulty"><option value="">%s</option>%s</select></label><label>%s <select id="mode"><option value="all">%s</option><option value="wrong">%s</option><option value="bookmarked">%s</option><option value="unanswered">%s</option></select></label><button id="exam-mode" hidden>%s</button><button id="finish-exam" hidden>%s</button><span id="timer"></span><p id="filter-count"></p></section>' % (
            ui('Search', '搜索'), ui('Question / topic / keyword', '题号 / 考点 / 关键词'), ui('Difficulty', '难度'), ui('All', '全部'), difficulty_options, ui('Show', '练习范围'), ui('All questions', '全部题'), ui('Incorrect', '错题'), ui('Bookmarked', '收藏 / 待重做'), ui('Unanswered', '未作答'), ui('Start timed practice', '开始计时闭卷练习'), ui('End timed practice', '结束闭卷练习')))
    for c in chapters:
        body.append('<section class="chapter" id="%s"><h2 class="ch-title">%s</h2><p class="source">%s</p><div class="chapter-notes">%s</div>' %
                    (c['id'], html.escape(c['title']), html.escape(c['source']), base.blocks(c['notes'])))
        for section in c.get('sections', []):
            body.append(render_lesson(section, input_dir, language))
        body.extend(render_figure(f, input_dir) for f in c.get('figures', []))
        if c['id'] in question_chapters:
            body.append('<h3 id="practice-%s">%s</h3>' % (c['id'], ui('Practice', '练习')))
        for q in questions:
            if q['chapter'] == c['id']:
                lesson_href = data.get('lesson_base', '') + '#' + q.get('lesson_id', c['id'])
                rendered = render_question(q, input_dir, language)
                # Review links follow the complete question and answer; metadata does not interrupt the stem.
                review_link = '<p class="learning-purpose"><a href="%s">%s</a></p>' % (html.escape(lesson_href), ui('Review the related explanation', '回看对应讲解'))
                body.append(rendered.rsplit('</div>', 1)[0] + review_link + '</div>')
        body.append('</section>')
    if questions:
        body.append('<div class="final-stats" id="final-stats"></div><button class="reset">%s</button>' % ui('Reset all answers', '重置全部作答'))
    body.append('</main><div id="selfcheck" hidden></div>')
    if data.get('sidebar'):
        body.append('</div>')
    digest = data.get('storage_digest') or hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    config = {'storage': 'ai_review_' + digest, 'sections': [[c['id'], c['title']] for c in chapters], 'examMinutes': data.get('exam_minutes'), 'language': language}
    js = 'window.REVIEW_CONFIG=' + json.dumps(config, ensure_ascii=True).replace('<', '\\u003c') + ';\n' + Path(__file__).with_name('review_state.js').read_text(encoding='utf-8') + '\n' + Path(__file__).with_name('review.js').read_text(encoding='utf-8')
    assets = Path(base.ASSET_DIR)
    scripts = [(assets / n).read_text(encoding='utf-8') for n in ('katex.min.js', 'auto-render.min.js')]
    extras = ''
    if data.get('sidebar'):
        extras += r'''
        (function(){
          var nav=document.getElementById('chapter-sidebar'), toggle=document.getElementById('side-toggle');
          var hero=document.querySelector('header.hero'), pending=false;
          var headings=Array.from(document.querySelectorAll('main section.chapter[id],main article.lesson[id],main h3[id]'));
          function update(){
            pending=false;
            var mobile=matchMedia('(max-width:900px)').matches;
            var height=mobile?0:hero.getBoundingClientRect().height;
            document.documentElement.style.setProperty('--hero-height',height+'px');
            var active=null,offset=height+(mobile?65:30);
            headings.forEach(function(el){if(el.getClientRects().length&&el.getBoundingClientRect().top<=offset)active=el;});
            var section=active&&active.closest('section.chapter[id]');
            nav.querySelectorAll('.side-item').forEach(function(a){
              var on=!!section&&a.dataset.ch===section.id;
              a.classList.toggle('active',on);
              if(on)a.setAttribute('aria-current','location');else a.removeAttribute('aria-current');
            });
            nav.querySelectorAll('.side-sections a,.side-practice').forEach(function(a){
              a.classList.toggle('current',!!active&&a.getAttribute('href')==='#'+active.id);
            });
          }
          function schedule(){if(!pending){pending=true;requestAnimationFrame(update);}}
          toggle.addEventListener('click',function(){var open=toggle.getAttribute('aria-expanded')!=='true';toggle.setAttribute('aria-expanded',String(open));nav.classList.toggle('mobile-open',open);});
          nav.querySelectorAll('a').forEach(function(a){a.addEventListener('click',function(){toggle.setAttribute('aria-expanded','false');nav.classList.remove('mobile-open');schedule();});});
          window.addEventListener('scroll',schedule,{passive:true});window.addEventListener('resize',schedule);
          window.addEventListener('hashchange',schedule);window.addEventListener('load',schedule);
          new ResizeObserver(schedule).observe(hero);update();
        })();
        '''
    scripts += [js, extras]
    css=''' .source{font-size:12px;color:var(--muted)} nav{margin:12px 0}a{color:var(--accent)}.fs-row{flex-wrap:wrap}.q[hidden]{display:none}.controls{display:flex;gap:12px;flex-wrap:wrap}.controls label{display:flex;gap:6px;align-items:center}input,select,textarea{font:inherit;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:8px}textarea{display:block;width:100%;min-height:110px;margin:10px 0}.bookmark{margin-left:auto;cursor:pointer}.bookmarked{border:2px solid var(--accent2)}.q-top{flex-wrap:wrap}.lecture-figure,.question-figure{margin:16px 0;break-inside:avoid}.lecture-figure img,.question-figure img{max-width:100%;height:auto}.lecture-figure figcaption,.question-figure figcaption{color:var(--muted);font-size:12px}.exam-active .sol,.exam-active .lecture-figure,.exam-active .source{display:none!important}.exam-active .opt.correct,.exam-active .opt.wrong{color:var(--text)!important;background:var(--card)!important;border-color:var(--line)!important}.exam-active .chapter>.ch-title~p,.exam-active .chapter>.ch-title~ul,.exam-active .chapter>.ch-title~ol,.exam-active .chapter>.ch-title~.tbl-wrap{display:none}@media print{header.hero{position:static}.controls,.bookmark,.reset,.rev-btn,textarea{display:none}.sol{display:block!important}.q{break-inside:avoid}}'''
    css += '.exam-active .chapter-notes,.exam-active #final-stats{display:none!important}'
    css += '.lesson{padding:12px 0;line-height:1.9}.lesson-title{font-weight:700}.learning-index ul{columns:2}.learning-index li{break-inside:avoid;margin:8px 0}.lesson-links{font-size:14px}.learning-purpose{font-size:14px}html{scroll-behavior:smooth}article[id],h3[id],section[id],.q[id]{scroll-margin-top:110px}.exam-active .learning-index,.exam-active .learning-purpose,.exam-active nav{display:none!important}.katex-display{overflow-x:auto;overflow-y:hidden}@media(max-width:700px){.learning-index ul{columns:1}.lesson h3{font-size:19px}}'
    css += 'html{scroll-behavior:auto}.mi{display:inline-block;max-width:100%;overflow-x:auto;vertical-align:middle;padding:2px 0}.lesson p,.source,.qtext,.sol-body{overflow-wrap:anywhere}article[id],h3[id],section[id],.q[id]{scroll-margin-top:130px}@media(max-width:700px){header.hero{position:static}article[id],h3[id],section[id],.q[id]{scroll-margin-top:16px}.controls label{flex-wrap:wrap;max-width:100%}.controls input,.controls select{max-width:100%}.final-stats .fs-row>span{min-width:0!important}}'
    css += '.notation{margin:12px 0;font-size:16px}.notation p{margin-bottom:0;overflow-wrap:anywhere}.learning-index summary{cursor:pointer;font-weight:600;padding:10px 0}.learning-index details+details{border-top:1px solid var(--line)}'
    css += '.language-support{margin:12px 0;font-size:15px}.language-support summary{cursor:pointer;color:var(--muted)}'
    if data.get('sidebar'):
        css += '''
        :root{--hero-height:100px}.hero-inner{max-width:1320px}
        .review-layout{display:grid;grid-template-columns:260px minmax(0,960px);gap:22px;max-width:1320px;margin:0 auto;padding:20px 20px 60px;align-items:start}
        .review-layout main{min-width:0;width:100%;max-width:none;padding:0;margin:0}
        .side-shell{position:sticky;top:calc(var(--hero-height) + 16px);min-width:0}
        nav.side{margin:0;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;box-shadow:var(--shadow);max-height:calc(100dvh - var(--hero-height) - 32px);overflow:auto;overscroll-behavior:contain}
        .side-title{font-size:17px;font-weight:700;padding:4px 8px}.side-hint{font-size:11px;color:var(--muted);padding:0 8px;margin:4px 0 12px}
        .side-group{margin:5px 0 9px}.side-item{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:5px;padding:10px;border:1px solid transparent;border-radius:9px;text-decoration:none;color:var(--text)}
        .side-item:hover,.side-item.active{background:var(--bg);border-color:var(--accent)}.side-item.active{box-shadow:inset 3px 0 var(--accent)}
        .side-t{font-size:13px;font-weight:600;overflow-wrap:anywhere}.side-n{font-size:11px;color:var(--muted);align-self:center}.side-item.done .side-t{color:var(--good)}
        .side-b{grid-column:1/-1;height:4px;background:var(--line);border-radius:99px;overflow:hidden}.side-b i{display:block;height:100%;width:0;background:var(--accent);transition:width .2s}
        .side-sections{margin:0 8px;font-size:12px}.side-sections summary{cursor:pointer;padding:6px 0;color:var(--muted)}
        .side-sections a{display:block;padding:6px 8px;border-left:2px solid var(--line);text-decoration:none;color:var(--text);overflow-wrap:anywhere}
        .side-sections a:hover,.side-sections a.current{color:var(--accent);background:var(--bg);border-color:var(--accent)}
        .side-practice,.side-back{display:block;padding:4px 16px;font-size:12px}.side-practice.current{font-weight:700}.side-back{border-top:1px solid var(--line);padding-top:10px}
        #side-toggle{display:none}.review-layout [id]{scroll-margin-top:calc(var(--hero-height) + 24px)}
        .exam-active .side-shell{display:none}.exam-active .review-layout{grid-template-columns:minmax(0,960px);justify-content:center}
        @media(max-width:900px){header.hero{position:static}.review-layout{display:block;padding:12px}.side-shell{top:0;z-index:40;margin-bottom:16px;background:var(--bg)}
          #side-toggle{display:block;width:100%;padding:12px 16px;font:inherit;font-weight:700;text-align:left;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:10px;cursor:pointer}
          nav.side{display:none;max-height:calc(75dvh - 50px)}nav.side.mobile-open{display:block;margin-top:5px}.review-layout [id]{scroll-margin-top:64px}.side-t{font-size:14px}
        }
        @media print{.side-shell{display:none}.review-layout{display:block;padding:0}}
        '''
    css += '.exam-active .rev-btn,.exam-active .reset,.exam-active .prog,.exam-active #selfcheck{display:none!important}.opt.selected{outline:2px solid var(--accent)}.exam-active .opt .ol{background:var(--panel)!important;border-color:var(--line)!important;color:var(--text)!important}.exam-active .opt{animation:none!important}'
    return '<!doctype html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><style>%s\n%s\n%s</style></head><body>%s%s</body></html>' % (language, title, base.katex_css_inline(), base.CSS, css, '\n'.join(body), ''.join('<script>%s</script>' % s for s in scripts))


def main():
    parser = argparse.ArgumentParser(description='Build a self-contained offline review (Python 3.9+).')
    parser.add_argument('input', type=Path, help='Input JSON; relative image paths resolve beside this file')
    parser.add_argument('output', type=Path, help='Output HTML')
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
        result = build(data, args.input.resolve().parent)
        args.output.write_text(result, encoding='utf-8')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print('Written %s: %d questions' % (args.output, len(data['questions'])))


if __name__ == '__main__':
    main()
