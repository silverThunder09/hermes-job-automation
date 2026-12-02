"""Closed syntax for automatic clearance; never infer from a partial match."""
import re
from typing import Optional


_TECH = r'(?:Java|Spring(?: (?:Boot|Framework))?)'
_TECH_LIST = rf'{_TECH}(?: (?:및|과|와) {_TECH})*'
_BACKEND = r'(?:백엔드|백앤드|back[ -]?end)'
_TARGET = rf'{_BACKEND}(?: (?:API|서비스|서버|시스템|플랫폼|애플리케이션))?(?:를|을)?'
_ACTION = r'(?:개발|설계|구축|운영|유지보수)'
_BACKEND_DUTY = re.compile(rf'{_TARGET} {_ACTION}(?:합니다)?', re.I)
_TITLE = re.compile(rf'(?:(?:(?P<tech>{_TECH_LIST}) )?(?:(?:콘텐츠|데이터|서비스) 플랫폼 )?'
                    rf'(?P<backend>{_BACKEND})(?: (?:신입|개발자|개발 엔지니어|엔지니어|개발)){{0,2}}'
                    r'(?: ?\(신입\))?|신입 개발자)', re.I)
# These objects occur in multiple occupations. They corroborate a backend
# title, unlike a duty that explicitly says the work itself is backend work.
_INGEST = r'(?:대용량 )?(?:자동 )?(?:입수|수집(?:\(입수\))?) 파이프라인(?: 시스템)?'
_INGEST_DUTY = re.compile(rf'(?:(?:미디어 |데이터 )?{_INGEST} 구축: )?'
                          rf'(?:(?:미디어 )?데이터가 유입되는 첫 단계인 )?{_INGEST}을 '
                          r'(?:설계하고 )?(?:구축|개발)합니다')
_OFFICE_SYSTEM = r'(?:음원/음반 유통망|콘텐츠 관리|(?:대규모 작업을 위한 )?운영 포털) 시스템'
_OFFICE_DUTY = re.compile(rf'(?:백오피스 개발 및 운영: )?{_OFFICE_SYSTEM}(?:, {_OFFICE_SYSTEM}){{0,3}}을 '
                          r'개발(?:하고 운영)?합니다')
_DUTY = re.compile(rf'(?P<tech>{_TECH_LIST})(?: (?:기반|기반의))? {_TARGET} (?P<action>{_ACTION})(?:합니다|하며|하고)?', re.I)
_INSTRUMENTAL = re.compile(rf'(?P<tech>{_TECH_LIST})(?:으로|로) '
                           rf'(?:(?:고객 선호|사용자|서비스) 데이터를 (?:처리|분석)하는 )?'
                           rf'{_TARGET} (?P<action>{_ACTION})(?:합니다|하며|하고)?', re.I)
_UNSUPPORTED_TECH = re.compile(rf'(?P<tech>{_TECH})(?:은|는|을|를) 사용하지 (?:않습니다|않고)', re.I)
_COORDINATION = re.compile(r'(?<=하며) |(?<=하고) |(?<=않고) ')
_SUBJECT = rf'(?:{_TECH}|HTTP|REST|SQL|Git|Docker|AWS|Linux|RDBMS)'
_STACK_CHIP = re.compile(rf'(?:{_SUBJECT}|Elasticsearch|Kafka|Kotlin|MongoDB|MySQL|PostgreSQL|RabbitMQ|Go|Golang|FFmpeg|Python)', re.I)
_SKILL = re.compile(rf'{_SUBJECT} (?:(?:기초|기본) )?(?:지식|이해|경험|활용 능력)')
_FOUNDATION = re.compile(r'(?:관계형 데이터베이스\(RDBMS\)와 SQL|HTTP와 REST)에 대한 기본 이해')
_TECH_EXPERIENCE = re.compile(rf'(?P<tech>{_TECH})(?:[을를] 활용한)? 프로젝트 경험(?: 우대)?', re.I)
_CERTIFICATE = re.compile(r'(?:Docker|AWS|Linux) 자격증 필수')
_PREFERENCE = re.compile(rf'(?:{_SUBJECT}(?: 경험)?|경력자|경력 [1-9][0-9]{{0,2}}년 이상) 우대(?:합니다)?', re.I)
_ADMIN = r'[가-힣]{1,20}(?:특별시|광역시|특별자치시|시|군|구|읍|면|동|리|가)'
_NUMBER = r'[0-9]{1,5}(?:-[0-9]{1,5})?'
_ROAD = rf'[가-힣A-Za-z0-9]{{1,26}}(?:대로|로|길)(?:[0-9]{{1,5}}번길)? ?{_NUMBER}'
_ADDRESS_SUFFIX = re.compile(rf'(?:{_ADMIN} ){{0,4}}{_ROAD}|{_ADMIN}(?: {_ADMIN}){{0,3}}')
_LOCALITY_TAIL = re.compile(rf'(?:[가-힣0-9]{{1,16}}(?:읍|면|동|리|가) ){{0,2}}{_ROAD}'
                            r'|(?:[가-힣0-9]{1,16}(?:읍|면|동|리|가))(?: [가-힣0-9]{1,16}(?:동|리|가))?')
# Scope is province/municipality, not street geocoding. Unknown combinations
# intentionally require review rather than treating an arbitrary suffix as a city.
_METRO_LOCALITIES = {
    '서울': frozenset('종로구 중구 용산구 성동구 광진구 동대문구 중랑구 성북구 강북구 도봉구 노원구 은평구 '
                    '서대문구 마포구 양천구 강서구 구로구 금천구 영등포구 동작구 관악구 서초구 강남구 송파구 강동구'.split()),
    '경기': frozenset('수원시 성남시 의정부시 안양시 부천시 광명시 평택시 동두천시 안산시 고양시 과천시 구리시 '
                    '남양주시 오산시 시흥시 군포시 의왕시 하남시 용인시 파주시 이천시 안성시 김포시 화성시 광주시 '
                    '양주시 포천시 여주시 연천군 가평군 양평군'.split()),
    '인천': frozenset('제물포구 영종구 미추홀구 연수구 남동구 부평구 계양구 서해구 검단구 강화군 옹진군'.split()),
}


def title_technologies(text: str) -> Optional[tuple[str, ...]]:
    """Parse a plain occupation title; None means unsupported, () no stated tech."""
    match = _TITLE.fullmatch(text)
    if match is None:
        return None
    return _technologies(match['tech'] or '')


def _technologies(text: str) -> tuple[str, ...]:
    return tuple('Spring' if match[0].lower().startswith('spring') else 'Java'
                 for match in re.finditer(_TECH, text, re.I))


def stack_chip(text: str) -> bool:
    return _STACK_CHIP.fullmatch(text) is not None


def listed_technology(text: str) -> Optional[str]:
    return _technologies(text)[0] if re.fullmatch(_TECH, text, re.I) else None


def preferred_technology(text: str) -> Optional[str]:
    match = _TECH_EXPERIENCE.fullmatch(text)
    return listed_technology(match['tech']) if match else None


def address_suffix(province: str, text: str) -> bool:
    """Verify the municipality's parent; hold unrecognized sub-address shapes."""
    if not text:
        return True
    if province not in _METRO_LOCALITIES:
        return _ADDRESS_SUFFIX.fullmatch(text) is not None
    locality, _, tail = text.partition(' ')
    return locality in _METRO_LOCALITIES[province] and (not tail or _LOCALITY_TAIL.fullmatch(tail) is not None)


def preference(text: str) -> bool:
    return _PREFERENCE.fullmatch(text) is not None


def certificate(text: str) -> bool:
    return _CERTIFICATE.fullmatch(text) is not None


def supporting_qualification(text: str) -> bool:
    """Recognized statements that actually describe a candidate criterion."""
    return bool(_SKILL.fullmatch(text) or _FOUNDATION.fullmatch(text) or certificate(text) or text == '신입 지원 가능')


def backend_title(text: str) -> bool:
    match = _TITLE.fullmatch(text)
    return bool(match and match['backend'])


def system_duty(text: str) -> bool:
    return bool(_INGEST_DUTY.fullmatch(text) or _OFFICE_DUTY.fullmatch(text))


def backend_duty(text: str) -> bool:
    """A role can be established without naming any specific technology."""
    return _BACKEND_DUTY.fullmatch(text) is not None


def duty(text: str) -> Optional[tuple[tuple[str, str], ...]]:
    """Return owned technology assertions only for a complete duty statement."""
    clauses = _COORDINATION.split(text, maxsplit=1)
    facts = {}
    for clause in clauses:
        match = _DUTY.fullmatch(clause) or _INSTRUMENTAL.fullmatch(clause)
        if match is None:
            negated = _UNSUPPORTED_TECH.fullmatch(clause)
            if negated is None:
                return None
            tech = 'Spring' if negated['tech'].lower().startswith('spring') else 'Java'
            if tech in facts and facts[tech] != 'not_used':
                return None
            facts[tech] = 'not_used'
        else:
            for tech in _technologies(match['tech']):
                if tech in facts and facts[tech] != 'used':
                    return None
                facts[tech] = 'used'
    if len(clauses) > 1 and set(facts.values()) != {'used', 'not_used'}:
        return None
    if len(clauses) == 1 and text.endswith(('하며', '하고', '않고')):
        return None
    return tuple(facts.items())
