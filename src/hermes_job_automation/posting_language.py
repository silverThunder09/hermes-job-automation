"""Build verified vacancy facts and separate partial-match review cautions."""
import re
from datetime import date, datetime
from typing import Iterator, Optional
from unicodedata import normalize

from . import posting_syntax as syntax
from .posting_evidence import Evidence, Observation, Section, TextBlock

_LABELS = {
    '경력': 'experience', '지원경력': 'experience', '요구경력': 'experience', '최소경력': 'experience',
    '학력': 'education', '지원학력': 'education', '최소학력': 'education',
    '근무지': 'location', '근무지역': 'location', '근무장소': 'location', '근무주소': 'location',
    '고용형태': 'employment', '근무형태': 'employment', '계약형태': 'employment',
    '접수상태': 'status', '모집상태': 'status', '채용상태': 'status', '지원상태': 'status',
    '마감일': 'deadline', '접수마감일': 'deadline', '마감기한': 'deadline', '접수기간': 'deadline',
}
_LABELED = re.compile(r'(?<![가-힣])(?:실제\s*)?(' + '|'.join(r'\s*'.join(name) for name in _LABELS)
                      + r')(?:\s*:\s*|(?:은|는|이|가)\s+(?=20[0-9]{2}\s*[./년-]))')
_TECH = r'(?<![a-z0-9_])(?:java|spring)(?![a-z0-9_])'
_TOKEN = re.compile(_TECH, re.I)
_BACKEND = re.compile(r'백[엔앤]드|(?<![a-z])back[ -]?end(?![a-z])|(?:API|서버)(?:를|을)?\s*(?:설계|구축|개발)', re.I)
_NON_BACKEND = re.compile(r'프론트엔드|안드로이드|\bandroid\b|\bios\b|금형|(?:스프링|Spring)\s*제조|제조\s*생산|기계\s*설계', re.I)

_PREFERRED_TAIL = re.compile(r'^\s*(?:(?:실무|개발|경력|경험|소지자|보유자)\s*)*(?:을|를|은|는)?\s*'
                             r'(?:우대|가점|선호)(?:합니다|됩니다|함)?(?![가-힣])')
_CONTINUATION = re.compile(r'^(?:경험(?:자)?\s*|경력자\s*)?(?:우대|필수)(?:합니다|입니다|됨|함)?(?:[.!]|$)')
_NEGATIVE = re.compile(r'미사용|(?:사용|활용|지원|쓰지|적용)(?:하지)?\s*(?:하지\s*)?(?:않|안\s*함|하지\s*않)|안\s*(?:씁|쓰|사용)'
                       r'|사용\s*안|사용하지|쓰이지|제외|아닌|아닙니다|없습니다|불필요|없이|미지원')

_CLOSED = re.compile(r'(?:모집|채용|(?:지원\s*)?접수|지원)(?:[은는이가])?\s*(?:이미\s*|조기\s*)?'
                     r'(?:마감|종료|중단|완료|끝났)(?!\s*(?:일|기한|예정|임박|가?능|될|시|까지|시간|기간|20[0-9]{2}))'
                     r'|(?:더\s*이상\s*)?지원\s*할\s*수\s*없|지원\s*(?:불가능|불가)')
_ENTRY_DENIAL = (r'신입(?:[은는이가을를])?\s*(?:(?:지원|접수|모집|응시|채용)(?:[은는이가을를])?\s*)?'
                 r'(?:불가능|불가|제외|미채용|받지\s*않|(?:지원\s*)?할\s*수\s*없|대상\s*아님|하지\s*않)')
_ENTRY_DENIED = re.compile(_ENTRY_DENIAL)
_EXPERIENCED = re.compile(r'(?:경력자|경력직)\s*(?:만|에\s*한해|필수|전용|한정)|' + _ENTRY_DENIAL
                          + r'|(?:경력|실무(?:\s*(?:경험|경력))?|백엔드\s*개발(?:\s*경험)?)(?:이|은|는)?\s*'
                          r'(?:만\s*)?[1-9][0-9]*\s*년(?:\s*차)?\s*(?:이상|필수|↑|부터)'
                          r'|(?<![0-9])[1-9][0-9]*\s*년\s*이상의\s*(?:유급\s*)?(?:실무|개발|백엔드|경력)|경력\s*필수')
_DEGREE = re.compile(r'(?:(?:전문\s*)?학사|석사|박사|대졸|초대졸|전문대졸|[24]\s*년제|대학(?:교)?)\s*'
                     r'(?:학위\s*)?(?:이상|↑|졸업|필수|소지자|보유자|학력\s*보유|재학)')
_NOT_BACKEND = re.compile(r'(?:' + _BACKEND.pattern
                          + r')[^,，;；]{0,24}?(?:직무|업무|포지션)\s*(?:가|이|는|은)?\s*(?:아니|아닙|아님)', re.I)
_CONTRACT = re.compile(r'(?<![가-힣])(?:계약직|일용직|프리랜서|파견직)(?:으로|\s*(?:채용|고용|근무)|$)')
_JOB_LOCATION = re.compile(r'(?:실제\s*)?근무\s*(?:지역|지|주소|장소)(?:\s*:\s*|은\s+|는\s+|\s+)(.+)')
_PROVINCES = {'서울특별시': '서울', '경기도': '경기', '인천광역시': '인천', '부산광역시': '부산',
              '대구광역시': '대구', '대전광역시': '대전', '광주광역시': '광주', '울산광역시': '울산',
              '세종특별자치시': '세종', '제주특별자치도': '제주', '강원특별자치도': '강원',
              '충청북도': '충북', '충청남도': '충남', '전라북도': '전북', '전라남도': '전남',
              '경상북도': '경북', '경상남도': '경남', '전북특별자치도': '전북'}
_REGIONS = set(_PROVINCES.values()) | {'강원도', '제주도', '해외', '전국', '재택', '기타'}
_ADDITIONAL_REGION = re.compile(r'^(?:' + '|'.join(sorted(_PROVINCES, key=len, reverse=True)) + r'|(?:'
                                + '|'.join(sorted(_REGIONS)) + r')(?:광역시|특별시|지사|시|도))')
_COORDINATED_TECH = re.compile(r'(?:(?<=하며)|(?<=하고)|(?<=않고)|(?<=않으며)|(?<=지만)|(?<=반면))\s+(?=' + _TECH + r')', re.I)
_DEADLINE_PARTS = (
    r'(?P<year>20[0-9]{2})\s*(?P<sep>[-/])\s*(?P<month>[0-9]{1,2})\s*(?P=sep)\s*(?P<day>[0-9]{1,2})',
    r'(?P<year>20[0-9]{2})\s*\.\s*(?P<month>[0-9]{1,2})\s*\.\s*(?P<day>[0-9]{1,2})\.?',
    r'(?P<year>20[0-9]{2})\s*년\s*(?P<month>[0-9]{1,2})\s*월\s*(?P<day>[0-9]{1,2})\s*일',
)
_DEADLINES = tuple(re.compile(pattern + r'(?:\s+(?P<hour>[01]?[0-9]|2[0-3]):(?P<minute>[0-5][0-9]))?'
                              r'\s*(?:까지)?\s*(?:입니다\.?)?') for pattern in _DEADLINE_PARTS)
_MACHINE_DEADLINE = re.compile(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}(?:T[0-9]{2}:[0-9]{2})?')
_JUMPIT_PERIOD_NOTICE = re.compile(
    re.escape(normalize('NFKC', 'ㆍ')) + r'\s*접수\s*기간\s*:\s*상시지원\s*'
    r'\(본 공고는 모집 완료 시 조기 마감될 수 있습니다\.\)'
)
_EXPERIENCE_VALUE = re.compile(r'(?:경력\s*)?[1-9][0-9]{0,2}\s*년\s*(?:이상(?:\s*필수)?|~\s*[1-9][0-9]{0,2}\s*년)')


def _machine_deadline(raw: str) -> Optional[str]:
    if _MACHINE_DEADLINE.fullmatch(raw) is None:
        return None
    try:
        return datetime.fromisoformat(raw).isoformat(timespec='minutes') if 'T' in raw else date.fromisoformat(raw).isoformat()
    except ValueError:
        return None


def comparison(text: str) -> str:
    return ' '.join(normalize('NFKC', text).replace('\u200b', '').split())


def location(text: str, summary: Optional[str] = None) -> Optional[str]:
    if re.search(r'또는|및\s|[,/|;~()·∙ㆍ•]|\b선택\b', text):
        return None
    parts = text.split()
    if not parts:
        return None
    if summary and summary.split()[0] == '경기' and parts[0] in {'광주', '광주시'}:
        parts.insert(0, '경기')
    parts[0] = _PROVINCES.get(parts[0], parts[0])
    if parts[0] not in _REGIONS:
        return None
    for part in parts[1:]:
        if part in {'광주', '광주시'} and parts[0] == '경기':
            continue
        if part in _REGIONS or _ADDITIONAL_REGION.match(part):
            return None
    if len(parts) > 1 and parts[-1].isdigit() and not re.search(r'(?:로|길|동|리)\s+\d+$', text):
        return None
    if parts[:2] == ['경기', '광주']:
        parts[1] = '광주시'
    suffix = ' '.join(parts[1:])
    return ' '.join(parts) if syntax.address_suffix(parts[0], suffix) else None


def value_for(field: str, raw: str, summary: Optional[str] = None) -> Optional[str]:
    val = comparison(raw)
    compact = val.replace(' ', '')
    if field == 'location':
        return location(val, summary)
    if field == 'education':
        if compact in {'무관', '학력무관'}:
            return 'any'
        if compact in {'고졸', '고졸이상', '고등학교졸업', '고등학교졸업이상'}:
            return 'high_school'
        return 'degree' if _DEGREE.fullmatch(val) or compact in {'대졸', '전문대졸', '초대졸'} else None
    if field == 'experience':
        if compact in {'신입', '경력무관', '신입/경력', '신입·경력', '유급백엔드경력0년', '0년'}:
            return 'entry'
        return 'experienced' if _EXPERIENCED.fullmatch(val) or _EXPERIENCE_VALUE.fullmatch(val) else None
    if field == 'employment':
        return {'정규직': 'permanent', '인턴': 'intern', '계약직': 'contract', '파견직': 'other',
                '일용직': 'other', '프리랜서': 'other'}.get(compact)
    if field == 'status':
        if compact in {'지원하기', '지원하러가기', '접수중', '모집중', '채용중', '지원가능', '상시지원'}:
            return 'open'
        if compact in {'마감', '종료', '마감됨', '지원마감', '모집마감', '접수마감', '채용마감'} or _CLOSED.search(val):
            return 'closed'
        return None
    if field == 'deadline':
        if re.fullmatch(r'상시(?:채용|모집|지원)?|채용시(?:마감|까지)?', compact):
            return 'rolling'
        for pattern in _DEADLINES:
            match = pattern.fullmatch(val)
            if not match:
                continue
            try:
                day = tuple(int(match[name]) for name in ('year', 'month', 'day'))
                if match['hour'] is not None:
                    return datetime(*day, int(match['hour']), int(match['minute'])).isoformat(timespec='minutes')
                return date(*day).isoformat()
            except ValueError:
                return None
        return None
    return val or None


def _source_clauses(section: Section) -> Iterator[tuple[int, str]]:
    index = 0
    while index < len(section.blocks):
        start = index
        block = section.blocks[index]
        index += 1
        if block.href is not None:
            continue
        text = block.text
        if index < len(section.blocks):
            following = section.blocks[index]
            label = _LABELED.search(comparison(text))
            next_text = comparison(following.text)
            # Only continue a recognized label or trailing qualifier within
            # the same DOM owner. Never join across paragraphs or links.
            if (following.href is None and following.owner == block.owner
                    and not _LABELED.search(next_text) and not next_text.startswith(('•', 'ㆍ', '-'))
                    and ((label is not None and text.rstrip().endswith((':', '：')))
                         or _CONTINUATION.fullmatch(next_text))):
                text += '\n' + following.text
                index += 1
        if section.kind in {'title', 'duties', 'required', 'preferred'}:
            # A comma can introduce an example or a list of objects. Never
            # promote a fragment of the owned statement to affirmative evidence.
            yield start, text
        else:
            yield from ((start, clause) for clause in _clauses(text))


def _clauses(text: str) -> Iterator[str]:
    # A labeled deadline value is indivisible, including any trailing marker.
    # Prose splitting is for diagnostics only, never for proving such values.
    if any(_LABELS[match[1].replace(' ', '')] == 'deadline' for match in _LABELED.finditer(comparison(text))):
        yield text.strip()
        return
    for sentence in re.split(r'[;；]|(?<!\d)\.(?=\s|$)', text):
        start = depth = 0
        # A comma in an explicit value can denote multiple workplaces or
        # employment types. Never select one element of that value.
        normalized = comparison(sentence)
        if not (_LABELED.search(normalized) or _JOB_LOCATION.search(normalized)):
            for index, char in enumerate(sentence):
                if char in '(（':
                    depth += 1
                elif char in ')）':
                    depth = max(0, depth - 1)
                elif depth == 0 and char in ',，':
                    yield sentence[start:index].strip().lstrip('•ㆍ·-').lstrip()
                    start = index + 1
        if sentence[start:].strip():
            yield sentence[start:].strip().lstrip('•ㆍ·-').lstrip()


def _required_match(pattern: re.Pattern, text: str, preferred_section: bool) -> Optional[re.Match]:
    for match in pattern.finditer(text):
        tail = text[match.end():match.end() + 100]
        if _PREFERRED_TAIL.match(tail):
            continue
        if (not preferred_section or re.search(r'필수|전용|한정|에\s*한해|불가', match[0])
                or re.match(r'\s*(?:필수|만\s*지원)', tail)):
            return match
    return None


def _technology_cautions(text: str) -> Iterator[tuple[str, str]]:
    for clause in _COORDINATED_TECH.split(text):
        if _NEGATIVE.search(clause):
            for token in sorted({match[0].title() for match in _TOKEN.finditer(clause)}):
                yield token, 'not_used'
        elif _BACKEND.search(clause) and re.search(r'(?:Python|Go|Kotlin|Node(?:\.js)?|C#|PHP|Ruby|Rust)(?:만|\s*전용)', clause, re.I):
            yield 'Java', 'not_used'
            yield 'Spring', 'not_used'


def _body_facts(text: str, kind: str, summary_location: Optional[str]) -> Iterator[tuple[str, Optional[str]]]:
    # A new-grad-specific prohibition is an experience rule, but neither it
    # nor unrelated experience prose can suppress an independent closing notice.
    if _CLOSED.search(_ENTRY_DENIED.sub(' ', text)):
        yield 'status', 'closed'
    if kind == 'supplemental':
        return
    if kind == 'required' and text == '신입 지원 가능':
        yield 'experience', 'entry'
    preferred = kind == 'preferred'
    labels = list(_LABELED.finditer(text))
    names = set()
    for index, label in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
        key = label[1].replace(' ', '')
        name = _LABELS[key]
        names.add(name)
        raw = text[label.end():end].strip()
        if (preferred and name in {'education', 'experience'} and not key.startswith(('최소', '요구'))
                and re.search(r'필수|전용|한정|에\s*한해|불가|만\s*지원', raw) is None):
            continue
        value = value_for(name, raw, summary_location)
        yield name, value
        if key == '접수기간':
            # Keep the usual deadline veto and also cross-check a separate
            # period notice. A body hint alone cannot verify either field.
            yield 'application_period', value

    if 'location' not in names:
        workplace = _JOB_LOCATION.search(text)
        if workplace:
            yield 'location', value_for('location', workplace[1], summary_location)

    for name, pattern, value in (('experience', _EXPERIENCED, 'experienced'), ('education', _DEGREE, 'degree')):
        if _required_match(pattern, text, preferred):
            yield name, value
    contract = _required_match(_CONTRACT, text, preferred)
    if contract:
        yield 'employment', 'contract' if contract[0].startswith('계약직') else 'other'
    if _NOT_BACKEND.search(text):
        yield 'role', 'other'
    if not preferred:
        yield from _technology_cautions(text)


def _covered(kind: str, text: str, summary_location: Optional[str]) -> bool:
    """Account for all text in the trusted section; unknown language cannot pass."""
    if kind == 'title':
        return syntax.title_technologies(text) is not None
    if kind == 'duties':
        return syntax.backend_duty(text) or syntax.system_duty(text) or syntax.duty(text) is not None
    if kind == 'supplemental':
        return text in {'지원하기', '지원 마감'}

    labels = _LABELED.match(text)
    if labels:
        name = _LABELS[labels[1].replace(' ', '')]
        return value_for(name, text[labels.end():], summary_location) is not None
    if kind == 'required':
        return bool(syntax.supporting_qualification(text) or syntax.preference(text) or syntax.duty(text))
    if kind == 'preferred':
        return syntax.preference(text) or syntax.preferred_technology(text) is not None
    if kind == 'other' and (syntax.preference(text) or syntax.certificate(text)):
        return True
    tech = syntax.duty(text)
    return bool(tech and all(value == 'not_used' for _, value in tech))


def _qualifies_as_requirement(text: str) -> bool:
    label = _LABELED.match(text)
    if label:
        return _LABELS[label[1].replace(' ', '')] in {'education', 'experience'}
    return syntax.supporting_qualification(text)


def compile_evidence(posting_id: str, url: str, stamp: str, fields: list[tuple[str, str, str]],
                     sections: list[Section], *, matched: bool, required_sections: frozenset[str],
                     stack: tuple[str, ...] = ()) -> Evidence:
    observations = []

    def emit(field, raw, section, value, block_index=None, *, verified=True):
        observations.append(Observation(field, raw, section, url, stamp, value, block_index, verified))

    for name, raw, label in fields:
        if name == 'disabled_action':
            emit('application_action', raw, label, None)
            emit('status', raw, label, None)
        elif name == 'application_action':
            status = value_for('status', raw)
            emit(name, raw, label, status)
            emit('status', raw, label, status)
        elif name == 'deadline_machine':
            # Corroboration can veto the display value, not replace it or
            # become a verified raw display value in the storage payload.
            emit('deadline', raw, label, _machine_deadline(raw), verified=False)
        elif name == 'unsupported_scope':
            emit('coverage', raw, label, None)
        else:
            emit(name, raw, label, value_for(name, raw))
    summary = next((item.value for item in observations if item.field == 'location' and item.value), None)
    emit('capture', 'HTML', 'capture', 'matched')
    emit('capture', 'displayed text', 'capture', 'matched' if matched else 'mismatch')
    covered_sections = set()
    qualifications_recognized = False
    title = next((raw for name, raw, _ in fields if name == 'title'), '')
    titled_backend = syntax.backend_title(comparison(title))
    if _NON_BACKEND.search(title):
        emit('role', title, 'title', 'other', verified=False)
    for section in [Section('title', 'title', title, (TextBlock(title, 0),)), *sections]:
        if section.kind == 'deadline':
            # A dedicated value is not a prose list. Do not split or strip its
            # punctuation before parsing it or binding it to the storage input.
            if len(section.blocks) != 1 or section.blocks[0].href is not None:
                emit('coverage', section.text, section.label, None)
            else:
                raw = section.blocks[0].text
                value = value_for('deadline', raw)
                emit('deadline', raw, section.label, value, 0)
                if value is None:
                    emit('coverage', raw, section.label, None, 0)
                else:
                    covered_sections.add(section.label)
            continue
        if section.kind != 'stack':
            for index, block in enumerate(section.blocks):
                if block.href is not None:
                    emit('coverage', block.text, section.label, None, index)
        elif not stack or section.blocks:
            emit('coverage', section.text, section.label, None)
        for index, raw in _source_clauses(section):
            text = comparison(raw)
            if section.kind in {'duties', 'required', 'preferred'}:
                text = re.sub(r'^[•ㆍ·∙-]\s*', '', text).removesuffix('.')
            if not text:
                continue
            # A whole Jumpit procedure bullet describes the application policy,
            # not a competing end date or an announcement of current status.
            if (section.label == '채용절차 및 기타 지원 유의사항'
                    and raw == section.blocks[index].text.strip() and _JUMPIT_PERIOD_NOTICE.fullmatch(text)):
                emit('application_period', raw, section.label, 'rolling', index)
                emit('early_closure', raw, section.label, 'possible', index)
                covered_sections.add(section.label)
                continue
            covered = _covered(section.kind, text, summary)
            if covered:
                if section.kind != 'required' or _qualifies_as_requirement(text):
                    covered_sections.add(section.label)
                    qualifications_recognized |= section.kind == 'required'
            else:
                emit('coverage', raw, section.label, None, index)
            for name, value in _body_facts(text, section.kind, summary):
                # Never promote a partial text match to an affirmative fact.
                emit(name, raw, section.label, value, index, verified=False)
            if section.kind == 'preferred' and (preferred := syntax.preferred_technology(text)):
                emit(preferred + '_preferred', raw, section.label, 'preferred', index)
            if covered and section.kind == 'duties':
                duties = syntax.duty(text) or ()
                if (syntax.backend_duty(text) or (titled_backend and syntax.system_duty(text))
                        or any(value == 'used' for _, value in duties)):
                    emit('role', raw, section.label, 'backend', index)
                for name, value in duties:
                    emit(name, raw, section.label, value, index)
    for label in sorted(required_sections - covered_sections):
        emit('coverage', label, 'required section without interpreted content', None)
    if qualifications_recognized:
        emit('qualifications', 'required statement interpreted', 'capture', 'present')
    for raw in stack:
        if technology := syntax.listed_technology(comparison(raw)):
            emit(technology + '_listed', raw, 'technology stack', 'listed')
    checked = Evidence(posting_id, url, stamp, tuple(observations), tuple(sections))
    if (any(item.field == 'application_period' and item.verified for item in observations)
            and checked.field('application_period')[0] != 'confirmed'):
        emit('coverage', 'inconsistent application period', 'capture', None)
    for raw in stack:
        if not syntax.stack_chip(comparison(raw)):
            emit('coverage', raw, 'technology stack', None)
    for technology in syntax.title_technologies(comparison(title)) or ():
        if checked.field(technology)[1] != 'used':
            # A title or a stack chip is not itself evidence of use in a duty.
            emit(technology, title, 'title', 'used', verified=False)
            emit('coverage', title, 'title', None)
    if not any(item.field == 'coverage' for item in observations):
        emit('coverage', 'required captured sections accounted for', 'capture', 'complete')
    return Evidence(posting_id, url, stamp, tuple(observations), tuple(sections))
