"""Offline Jumpit owner fixtures; not a replay of the complete live page."""
import json
from html import escape

import pytest

from hermes_job_automation.posting_inspection import inspect_posting_capture


TITLE = '콘텐츠 플랫폼 백엔드 개발(신입)'
PIPELINE = ('미디어 자동 입수 파이프라인 시스템 구축: 미디어 데이터가 유입되는 첫 단계인 '
            '대용량 자동 수집(입수) 파이프라인 시스템을 설계하고 개발합니다.')
BACKOFFICE = ('백오피스 개발 및 운영: 음원/음반 유통망 시스템, 콘텐츠 관리 시스템, '
              '대규모 작업을 위한 운영 포털 시스템을 개발하고 운영합니다.')
DATABASE = '관계형 데이터베이스(RDBMS)와 SQL에 대한 기본 이해'
UNKNOWN = {'state': 'unknown', 'value': None}


def inspect(*, title=TITLE, duties=(PIPELINE,), required=(DATABASE,), preferred=(), stack=()):
    rows = [('주요업무', duties), ('자격요건', required)]
    if preferred:
        rows.append(('우대사항', preferred))
    if stack:
        rows.append(('기술스택', stack))
    details, detail_text = [], []
    for label, items in rows:
        values = [escape(value) for value in items]
        markup = ''.join(f'<div>{value}</div>' for value in values) if label == '기술스택' else '\n'.join(values)
        details.append(f'<dl><dt>{label}</dt><dd><pre>{markup}</pre></dd></dl>')
        detail_text.extend((label, *items))
    summary = '포지션 경력/학력/마감일/근무지역 정보'
    html = (f'<main><div><h1>{escape(title)}</h1><a class="name" href="/company/example">예시</a></div>'
            f'<section><h2>포지션 상세 정보</h2>{"".join(details)}</section>'
            f'<section><h2>{summary}</h2><dl><dt>경력</dt><dd>신입</dd></dl></section></main>')
    text = '\n'.join((title, '예시', '포지션 상세 정보', *detail_text, summary, '경력', '신입'))
    payload = {'format': 'public-posting-capture-v1', 'source': 'jumpit_public_browser',
               'url': 'https://jumpit.saramin.co.kr/position/123', 'observed_at': '2026-12-02T15:37:18Z',
               'parts': [{'html': html, 'text': text}]}
    report = inspect_posting_capture(json.dumps(payload).encode())
    assert report['fields']['capture'] == {'state': 'confirmed', 'value': 'matched'}
    assert report['assessment'] == 'review' and not report['write_enabled'] and not report['collection_performed']
    return report['fields']


@pytest.mark.parametrize('duty', [PIPELINE, BACKOFFICE, '자동 수집 파이프라인 시스템을 설계하고 개발합니다.'])
def test_backend_title_corroborated_by_owned_system_work(duty):
    fields = inspect(duties=(duty,))
    assert fields['role'] == {'state': 'confirmed', 'value': 'backend'}
    assert fields['Java'] == fields['Spring'] == fields['employment'] == fields['coverage'] == UNKNOWN


@pytest.mark.parametrize('options', [
    {'duties': ('직무를 협의합니다.',)},
    {'title': '신입 개발자'},
    {'title': 'JavaScript 프론트엔드 개발자'},
    {'duties': (PIPELINE.replace('개발합니다', '개발하지 않습니다'),)},
    {'duties': ('지원자 프로젝트 예시, ' + PIPELINE,)},
    {'duties': ('미정',), 'required': (PIPELINE,), 'preferred': (BACKOFFICE,)},
])
def test_title_examples_wrong_owner_or_incomplete_statements_do_not_prove_role(options):
    assert inspect(**options)['role'] == UNKNOWN


@pytest.mark.parametrize('wording', ['Spring Framework 프로젝트 경험', '• Spring Framework를 활용한 프로젝트 경험'])
def test_declared_stack_preference_and_actual_duty_remain_distinct(wording):
    fields = inspect(duties=(PIPELINE, BACKOFFICE), stack=('Java', 'Go'),
                     preferred=(wording,))
    assert fields['Java'] == fields['Spring'] == UNKNOWN
    assert fields['Java_listed'] == {'state': 'confirmed', 'value': 'listed'}
    assert fields['Spring_preferred'] == {'state': 'confirmed', 'value': 'preferred'}
    assert fields['Spring_listed'] == fields['Java_preferred'] == UNKNOWN


def test_explicit_duty_still_proves_actual_use_but_not_other_listed_technologies():
    fields = inspect(duties=('Java로 백엔드 API를 개발합니다.',), stack=('Spring Boot',))
    assert fields['Java'] == {'state': 'confirmed', 'value': 'used'}
    assert fields['Spring_listed']['value'] == 'listed'
    assert fields['Spring'] == fields['Java_listed'] == UNKNOWN


def test_title_and_candidate_experience_do_not_supply_actual_or_listed_use():
    fields = inspect(title='Java 백엔드 개발자', duties=('업무 협의',),
                     required=('예: 학교 프로젝트에서 Java 백엔드 API 개발', 'HTTP와 REST에 대한 기본 이해'),
                     preferred=('Spring Framework 프로젝트 경험이 없어도 됩니다.',))
    assert fields['Java'] == fields['Spring'] == fields['Java_listed'] == fields['Spring_preferred'] == UNKNOWN
    assert fields['role'] == fields['employment'] == UNKNOWN


@pytest.mark.parametrize('requirement', [DATABASE, '• HTTP와 REST에 대한 기본 이해'])
def test_whole_owned_required_knowledge_is_evidence_of_a_qualification(requirement):
    fields = inspect(required=(requirement, '해석되지 않은 별도 요건'))
    assert fields['qualifications'] == {'state': 'confirmed', 'value': 'present'}
    assert fields['coverage'] == fields['employment'] == UNKNOWN


@pytest.mark.parametrize('options', [
    {'required': ('예시, ' + DATABASE,)},
    {'required': (DATABASE + '는 필요하지 않습니다.',)},
    {'required': ('추후 안내',), 'preferred': (DATABASE,)},
    {'required': ('Spring Framework 프로젝트 경험 우대',)},
])
def test_uncertain_or_preferred_wording_is_not_a_required_qualification(options):
    assert inspect(**options)['qualifications'] == UNKNOWN
