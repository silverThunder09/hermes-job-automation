"""Offline synthetic checks of the diagnostic CLI, not of live collection."""
import json
import os
from io import BytesIO, TextIOWrapper
from pathlib import Path
import zoneinfo

import pytest

from hermes_job_automation import cli
from hermes_job_automation.cloud_collection import load_cloud_batch
from hermes_job_automation.posting_inspection import inspect_posting_capture


SITES = ('jumpit_public_browser', 'zighang_public_browser')
STAMP = '2026-11-15T03:00:00.123456Z'


def capture(site, *, location='서울', experience='신입', education='학력무관', requirements='HTTP 이해',
            requirement_html=None, deadline='2026-12-30', date_markup=None, action_class='', split_owner=False,
            nested_editor=False, include_owner=True, preferred=None, opened=True, article_id=None):
    requirement_html = requirements if requirement_html is None else requirement_html
    date_markup = deadline if date_markup is None else date_markup
    title = 'Java 백엔드 신입 개발자'
    duty = 'Java 백엔드 API 개발'
    company = '합성 회사'
    action = '지원하기' if opened else '지원 마감'
    button = f'<button{action_class}>{action}</button>'
    fields = [('경력', experience, experience), ('학력', education, education), ('마감일', deadline, date_markup)]
    def part(html, text):
        return {'html': html, 'text': text}
    def lines(items):
        return '\n'.join(f'{k}\n{value}' for k, value, _ in items)
    if site == SITES[0]:
        url = 'https://jumpit.saramin.co.kr/position/123'
        fields += [('근무지역', location, location), ('고용형태', '정규직', '정규직')]
        details = [('주요업무', duty, duty), ('자격요건', requirements, requirement_html),
                   ('채용절차 및 기타 지원 유의사항', 'AWS 경험 우대', 'AWS 경험 우대')]
        if preferred is not None:
            details.append(('우대사항', preferred, preferred))
        header = f'<div><h1>{title}</h1><a class="name" href="/company/fixture">{company}</a></div>'
        detail_label = '포지션 상세 정보'
        summary_label = '포지션 경력/학력/마감일/근무지역 정보'
        detail = f'<section><h2>{detail_label}</h2>' + ''.join(
            f'<dl><dt>{k}</dt><dd><pre>{markup}</pre></dd></dl>' for k, _, markup in details) + '</section>'
        summary = f'<section><h2>{summary_label}</h2>' + ''.join(
            f'<dl><dt>{k}</dt><dd>{markup}</dd></dl>' for k, _, markup in fields) + '</section>'
        apply = f'<aside aria-label="포지션정보 우측 메뉴">{button}</aside>'
        if split_owner:
            html = f'<article id="position-123">{header}{summary}</article><article id="position-456">{detail}{apply}</article>'
            text = '\n'.join((title, company, summary_label, lines(fields), detail_label, lines(details), action))
        else:
            html = f'{header}{detail}{summary}{apply}'
            text = '\n'.join((title, company, detail_label, lines(details), summary_label, lines(fields), action))
            if article_id is not None:
                html = f'<article id="{article_id}">{html}</article>'
        parts = [part(f'<main>{html}</main>', text)]
    else:
        url = 'https://zighang.com/recruitment/11111111-2222-4333-8444-555555555555'
        fields += [('지역', location, location), ('채용 유형', '정규직', '정규직')]
        grid = '<div class="grid">' + ''.join(
            f'<div class="flex"><span>{k}</span><span>{markup}</span></div>' for k, _, markup in fields) + '</div>'
        duty_markup = f'<p>{duty}</p>'
        if nested_editor:
            duty_markup = f'<div class="ProseMirror">{duty_markup}</div>'
        preference_markup = f'<h3>우대사항</h3><p>{preferred}</p>' if preferred is not None else ''
        prose = (f'<div class="tiptap ProseMirror"><h3>담당업무</h3>{duty_markup}'
                 f'<h3>자격요건</h3><p>{requirement_html}</p><h3>기타사항</h3><p>AWS 경험 우대</p>{preference_markup}</div>')
        prose_text = f'담당업무\n{duty}\n자격요건\n{requirements}\n기타사항\nAWS 경험 우대'
        if preferred is not None:
            prose_text += f'\n우대사항\n{preferred}'
        parts = [part(f'<h1>{title}</h1>', title), part(f'<span>{company}</span>', company),
                 part(grid, lines(fields)), part(prose, prose_text), part(button, action)]
        if include_owner:
            children = ''.join(f'<div>{item["html"]}</div>' for item in parts)
            parts.append(part(f'<div class="lg:layout-x [--recruitment-detail-cta-height:46px]">{children}</div>',
                              '\n'.join(item['text'] for item in parts)))
    return {'format': 'public-posting-capture-v1', 'source': site, 'url': url, 'observed_at': STAMP, 'parts': parts}


def inspect(tmp_path, monkeypatch, capsys, raw):
    def forbidden(*args, **kwargs):
        pytest.fail('inspection crossed a file/settings/DB/network boundary')

    with monkeypatch.context() as guard:
        guard.setattr(Path, 'open', forbidden)
        guard.setattr('builtins.open', forbidden)
        guard.setattr(cli.Settings, 'load', forbidden)
        guard.setattr('hermes_job_automation.state.create_state_store', forbidden)
        guard.setattr('socket.socket.connect', forbidden)
        with TextIOWrapper(BytesIO(raw.encode('utf-8'))) as stream:
            guard.setattr('sys.stdin', stream)
            code = cli.main(['cloud-inspect'])
    assert not list(tmp_path.iterdir())
    return code, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('site', SITES)
@pytest.mark.parametrize('options,outcome,reason', [
    ({}, 'match', None),
    ({'location': '부산'}, 'excluded', 'location'),
    ({'education': '대졸 이상 우대'}, 'review', 'education:unknown'),
    ({'experience': '2년 이상', 'requirements': '신입 지원 가능'}, 'review', 'experience:conflict'),
    ({'experience': '2년 이상'}, 'excluded', 'experience'),
    ({'preferred': '경력: 2년 이상'}, 'match', None),
    ({'preferred': '학력: 대졸 이상'}, 'match', None),
    ({'preferred': '경력: 2년 이상 필수'}, 'review', 'experience:conflict'),
    ({'deadline': '채용 시 마감', 'opened': False}, 'excluded', 'status'),
    ({'opened': False}, 'excluded', 'status'),
    ({'deadline': '2026-11-12'}, 'review', 'status_deadline:conflict'),
    ({'deadline': '상시채용', 'date_markup': '<time datetime="상시채용">상시채용</time>'}, 'review', 'deadline:unknown'),
    ({'date_markup': '<time datetime="2026-02-30">2026-12-30</time>'}, 'review', 'deadline:unknown'),
    ({'date_markup': '<time datetime="2026-12-29">2026-12-30</time>'}, 'review', 'deadline:conflict'),
    ({'date_markup': '<time datetime="2026-12-30">2026-12-30</time>'}, 'match', None),
    ({'action_class': ' class="pointer-events-none!"'}, 'review', 'application_action:unknown'),
    ({'requirements': '학력:\n학력무관', 'requirement_html': '학력:<br>학력무관'}, 'match', None),
    ({'requirements': '학력:\n학력무관', 'requirement_html': '학력:<hr>학력무관'}, 'review', 'qualifications:unknown'),
])
def test_read_only_decisions(site, options, outcome, reason, tmp_path, monkeypatch, capsys):
    item = capture(site, **options)
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(item, ensure_ascii=False))
    assert code == 0 and report['assessment'] == outcome
    assert report['write_enabled'] is False and report['collection_performed'] is False
    assert report['url'] == item['url'] and report['observed_at'] == STAMP
    assert report['fields']['deadline']['state'] in {'confirmed', 'unknown', 'conflict'}
    if reason is not None:
        assert reason in report['reasons']
    else:
        assert report['reasons'] == []


@pytest.mark.parametrize('site,options', [(SITES[0], {'split_owner': True}), (SITES[0], {'article_id': 'position-456'}),
    (SITES[1], {'nested_editor': True}), (SITES[1], {'include_owner': False})])
def test_unproven_posting_owner_cannot_match(site, options, tmp_path, monkeypatch, capsys):
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(capture(site, **options)))
    assert code == 0 and report['assessment'] == 'review' and 'coverage:unknown' in report['reasons']


def test_single_matching_jumpit_article(tmp_path, monkeypatch, capsys):
    item = capture(SITES[0], article_id='position-123')
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(item))
    assert code == 0 and report['assessment'] == 'match'


def section_wrapped_jumpit(item, *, recommendation=''):
    html = item['parts'][0]['html']
    assert html.startswith('<main>') and html.endswith('</main>')
    content = html[len('<main>'):-len('</main>')]
    content += recommendation
    item['parts'][0]['html'] = f'<main><div><section><div><div>{content}</div></div></section></div></main>'
    return item


def test_jumpit_section_ancestors_preserve_posting_match(tmp_path, monkeypatch, capsys):
    item = section_wrapped_jumpit(capture(SITES[0]))
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(item))
    assert code == 0 and report['assessment'] == 'match'


def test_jumpit_recommendation_outside_posting_requires_review(tmp_path, monkeypatch, capsys):
    recommendation = '<div><h2>추천 포지션</h2><article id="position-999"><p>Java 백엔드</p></article></div>'
    item = section_wrapped_jumpit(capture(SITES[0]), recommendation=recommendation)
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(item))
    assert code == 0 and report['assessment'] == 'review'
    assert 'coverage:unknown' in report['reasons']


def test_unsupported_html_is_review_not_parser_error(tmp_path, monkeypatch, capsys):
    item = capture(SITES[0], date_markup='<![unrecognized]>2026-12-30')
    code, report = inspect(tmp_path, monkeypatch, capsys, json.dumps(item))
    assert code == 0 and report['assessment'] == 'review'


@pytest.mark.parametrize('case', ['wrong_type', 'wrong_host', 'non_utc', 'duplicate', 'huge', 'lone_surrogate'])
def test_malformed_input_fails_without_echo(case, tmp_path, monkeypatch, capsys):
    item = capture(SITES[0])
    if case == 'wrong_type':
        item['parts'] = None
    elif case == 'wrong_host':
        item['url'] = 'https://secret.invalid/position/123'
    elif case == 'non_utc':
        item['observed_at'] = '2026-11-15T03:00:00+09:00'
    elif case == 'huge':
        item['parts'][0]['html'] = 's' * (256 * 1024)
    elif case == 'lone_surrogate':
        item['parts'][0]['text'] = '\ud800'
    raw = json.dumps(item)
    if case == 'duplicate':
        raw = '{"source":"secret-value",' + raw[1:]
    code, report = inspect(tmp_path, monkeypatch, capsys, raw)
    assert code == 1 and report == {'status': 'error', 'message': 'Invalid posting inspection input.'}


def test_capture_is_not_a_writer_batch(tmp_path):
    source = tmp_path / 'capture.json'
    source.write_text(json.dumps(capture(SITES[0])), encoding='utf-8')
    with pytest.raises(ValueError, match='Invalid cloud collection batch'):
        load_cloud_batch(source)


@pytest.mark.parametrize('site', SITES)
def test_inspection_api_and_cli_return_no_source_body(site, tmp_path, monkeypatch, capsys):
    marker = 'UNRECOGNIZED-RAW-PARAGRAPH'
    raw = json.dumps(capture(site, requirements=marker), ensure_ascii=False)
    report = inspect_posting_capture(raw.encode('utf-8'))
    assert report['assessment'] == 'review'
    assert marker not in json.dumps(report)
    assert inspect(tmp_path, monkeypatch, capsys, raw) == (0, report)


@pytest.mark.parametrize('deadline,expected', [('2026-11-14', 'review'), ('2026-11-15', 'match'),
                                               ('2026-11-15 00:09', 'review')])
def test_korean_deadline_boundary_does_not_load_timezone_files(deadline, expected, monkeypatch, tmp_path):
    item = capture(SITES[0], deadline=deadline)
    item['observed_at'] = '2026-11-14T15:10:00Z'
    probe = str(tmp_path / 'never-probe')
    stat = os.stat
    prior = zoneinfo.TZPATH
    zoneinfo.ZoneInfo.clear_cache(only_keys=['Asia/Seoul'])

    def guard(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and os.fspath(path).startswith(probe):
            pytest.fail('inspection requested a timezone file')
        return stat(path, *args, **kwargs)

    try:
        zoneinfo.reset_tzpath([probe])
        monkeypatch.setattr(os, 'stat', guard)
        report = inspect_posting_capture(json.dumps(item).encode('utf-8'))
    finally:
        zoneinfo.reset_tzpath(prior)
    assert report['assessment'] == expected


def test_capture_before_supported_kst_period_is_rejected():
    item = capture(SITES[0])
    item['observed_at'] = '1988-07-15T15:10:00Z'
    with pytest.raises(ValueError, match='Invalid posting inspection input'):
        inspect_posting_capture(json.dumps(item).encode('utf-8'))
