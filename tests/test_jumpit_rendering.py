"""Same-observation desktop CSS evidence is diagnostic, not an eligibility override."""
import json
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from hermes_job_automation.posting_dom import parse
from hermes_job_automation.posting_inspection import inspect_posting_capture
from test_posting_inspection import capture, SITES


def desktop():
    item = capture(SITES[0])
    part = item['parts'][0]
    part['html'] = part['html'].replace('</a></div>', '</a><div><span title="안내">보너스</span></div><ul></ul></div>', 1)
    part['html'] = part['html'].replace('<button>지원하기</button>', '<div class="wrap"><div class="contents"><div>'
        '<button>지원하기</button><div>지원하기</div><ul></ul></div></div></div>')
    nodes = list(parse(part['html']).walk())
    badge = next(i for i, n in enumerate(nodes) if n.attrs.get('title') == '안내')
    action = next(i for i, n in enumerate(nodes) if n.tag == 'button')
    item.update(format='public-posting-capture-v2', rendering={'hidden_leaves': [badge, action + 1], 'visible_action': action})
    return item


def report(item):
    return inspect_posting_capture(json.dumps(item).encode())


def test_witness_explains_only_non_evidence_leaves():
    item = desktop()
    result = report(item)
    assert result['fields']['capture'] == {'state': 'confirmed', 'value': 'matched'}
    assert result['fields']['application_action']['value'] == 'open'
    assert result['assessment'] == 'review' and 'coverage:unknown' in result['reasons']
    item.pop('rendering')
    item['format'] = 'public-posting-capture-v1'
    assert 'capture:conflict' in report(item)['reasons']


@pytest.mark.parametrize('case', ['false_owner', 'false_action', 'unobserved', 'body_mismatch', 'extra_action', 'different_mirror'])
def test_render_witness_does_not_erase_other_differences(case):
    item = desktop()
    proof, part = item['rendering'], item['parts'][0]
    if case == 'false_owner':
        proof['hidden_leaves'][0] = 2
    elif case == 'false_action':
        proof['visible_action'] += 1
    elif case == 'unobserved':
        proof['hidden_leaves'] = []
    elif case == 'body_mismatch':
        part['text'] = part['text'].replace('HTTP 이해', '경력 필수')
    elif case == 'extra_action':
        part['text'] += '\n지원하기'
    else:
        part['html'] = part['html'].replace('<div>지원하기</div>', '<div>지원 마감</div>')
    result = report(item)
    assert result['assessment'] == 'review' and result['fields']['capture']['state'] != 'confirmed'


def test_browser_observer_binds_real_visible_button_and_css_leaves_offline():
    item = desktop()
    url = item['url']
    html = ('<!doctype html><meta charset="utf-8"><link rel="canonical" href="' + url + '">'
            '<style>span[title], button + div {display:none}</style>' + item['parts'][0]['html'])
    script = (Path(__file__).resolve().parents[1] / 'scripts/observe_jumpit_rendering.js').read_text(encoding='utf-8')
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch()
        page = browser.new_page()
        page.route('**/*', lambda route: route.fulfill(content_type='text/html; charset=utf-8', body=html)
                   if route.request.url == url else route.abort())
        page.goto(url)
        actual = page.evaluate(script)
        assert actual['rendering'] == item['rendering']
        assert report(actual)['fields']['capture']['value'] == 'matched'
        page.eval_on_selector('aside button ~ ul', "el => el.innerHTML = '<li><div class=ai_tooltip><div><em>면접 예상 질문</em>을 받아보세요!</div></div><svg></svg><span>AI 면접 코치</span></li>'")
        page.add_style_tag(content='.ai_tooltip {display:none}')
        tooltip = page.evaluate(script)
        assert report(tooltip)['fields']['capture']['value'] == 'matched'
        assert report(tooltip)['fields']['coverage']['state'] == 'unknown'
        page.eval_on_selector('em', "el => el.textContent = '경력 필수'")
        assert report(page.evaluate(script))['fields']['capture']['state'] != 'confirmed'
        page.add_style_tag(content='button {display:none} button + div {display:block}')
        swapped = page.evaluate(script)
        assert swapped['rendering']['visible_action'] is None
        assert report(swapped)['fields']['application_action']['state'] == 'unknown'


@pytest.mark.parametrize('split', [False, True])
def test_section_ancestor_cannot_assign_foreign_posting_identity(split):
    item = capture(SITES[0])
    part = item['parts'][0]
    if split:
        part['html'] = part['html'].replace('<main><div>', '<main><section><div>', 1).replace('</a></div>', '</a></div></section>', 1)
    else:
        part['html'] = part['html'].replace('<main>', '<main><section id="position-456">').replace('</main>', '</section></main>')
    assert report(item)['assessment'] == 'review'
