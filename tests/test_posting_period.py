"""Jumpit period notices are not advertised deadlines or current status."""
import json

import pytest

from hermes_job_automation import jumpit_evidence
from hermes_job_automation.posting_inspection import inspect_posting_capture
from test_posting_inspection import capture


NOTICE = 'ㆍ접수 기간 : 상시지원 (본 공고는 모집 완료 시 조기 마감될 수 있습니다.)'
SECTION = '채용절차 및 기타 지원 유의사항'


def posting(notice=NOTICE, **options):
    item = capture(jumpit_evidence.SOURCE, **{'deadline': '2026-12-22', **options})
    part = item['parts'][0]
    for key in ('html', 'text'):
        part[key] = part[key].replace('AWS 경험 우대', notice)
    return item


@pytest.mark.parametrize('opened,outcome,status', [(True, 'match', 'open'), (False, 'excluded', 'closed')])
def test_owned_period_preserves_separate_facts_and_observed_status(opened, outcome, status):
    item = posting(opened=opened)
    report = inspect_posting_capture(json.dumps(item).encode())
    assert report['assessment'] == outcome
    assert report['fields']['status'] == {'state': 'confirmed', 'value': status}
    assert not report['write_enabled'] and not report['collection_performed']
    evidence = jumpit_evidence.extract(item['url'], item['observed_at'], item['parts'])
    assert evidence.field('deadline') == ('confirmed', '2026-12-22')
    for field, expected in [('application_period', 'rolling'), ('early_closure', 'possible')]:
        assert evidence.field(field) == ('confirmed', expected)
        fact, = [obs for obs in evidence.observations if obs.field == field]
        assert (fact.raw, fact.section, fact.block_index) == (NOTICE, SECTION, 0)


@pytest.mark.parametrize('notice', [
    'ㆍ접수 기간 :', 'ㆍ접수 기간 : 별도 안내', NOTICE[:-1],
    NOTICE + ' 단, 2026-12-10까지', NOTICE.replace('상시지원', '2026-12-10까지 상시지원'),
    NOTICE.replace(' : ', ' :\n'),
])
def test_unaccounted_period_cannot_be_used_as_a_whole_notice(notice):
    item = posting(notice)
    report = inspect_posting_capture(json.dumps(item).encode())
    assert report['assessment'] == 'review' and 'coverage:unknown' in report['reasons']
    evidence = jumpit_evidence.extract(item['url'], item['observed_at'], item['parts'])
    assert evidence.field('early_closure') == evidence.field('application_period') == ('unknown', None)


@pytest.mark.parametrize('extra,reason', [
    ('마감일: 2026-12-10', 'deadline:conflict'), ('접수기간: 미정', 'deadline:unknown'),
    ('2026-12-10까지', 'coverage:unknown'), ('접수 마감', 'status:conflict'),
])
def test_whole_notice_does_not_hide_other_statements(extra, reason):
    item = posting(NOTICE + '\n' + extra)
    report = inspect_posting_capture(json.dumps(item).encode())
    assert report['assessment'] == 'review' and reason in report['reasons']


def test_second_body_period_is_not_reconciled_just_because_it_matches_summary():
    item = posting(NOTICE + '\n접수 기간: 2026-12-22')
    report = inspect_posting_capture(json.dumps(item).encode())
    assert report['assessment'] == 'review'
    evidence = jumpit_evidence.extract(item['url'], item['observed_at'], item['parts'])
    assert evidence.field('application_period')[0] != 'confirmed'


@pytest.mark.parametrize('options,reason', [
    ({'deadline': '미정'}, 'deadline:unknown'), ({'deadline': '2026-10-01'}, 'status_deadline:conflict'),
    ({'date_markup': '<time datetime="2026-12-10">2026-12-22</time>'}, 'deadline:conflict'),
    ({'action_class': ' disabled'}, 'application_action:unknown'),
])
def test_period_alone_cannot_verify_the_deadline_or_button(options, reason):
    report = inspect_posting_capture(json.dumps(posting(**options)).encode())
    assert report['assessment'] == 'review' and reason in report['reasons']


def test_notice_in_wrong_section_is_not_application_policy():
    item = capture(jumpit_evidence.SOURCE, preferred=NOTICE)
    evidence = jumpit_evidence.extract(item['url'], item['observed_at'], item['parts'])
    assert evidence.field('application_period') == evidence.field('early_closure') == ('unknown', None)
    assert inspect_posting_capture(json.dumps(item).encode())['assessment'] == 'review'