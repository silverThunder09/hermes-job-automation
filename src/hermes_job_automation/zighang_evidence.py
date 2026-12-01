"""Extract evidence from the observed public Zighang summary and prose DOM."""
import re

from .posting_dom import Node, bind_regions, deadline_time, owned_blocks, owned_text, parse, require, structural, validate_scope
from .posting_evidence import Evidence, Section
from .posting_language import comparison, compile_evidence

PLATFORM = '직행'
SOURCE = 'zighang_public_browser'
URL = re.compile(r'https://zighang\.com/recruitment/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})')
_FIELDS = {'경력': 'experience', '채용 유형': 'employment', '학력': 'education', '지역': 'location', '마감일': 'deadline',
           '출처': 'syndication_source'}
_SECTIONS = {'담당업무': 'duties', '자격요건': 'required', '우대사항': 'preferred', '마감기한': 'deadline', '기타사항': 'other'}
_REQUIRED_SECTIONS = frozenset({'담당업무', '자격요건', '기타사항'})


def _editor(node: Node) -> bool:
    return bool({'ProseMirror', 'tiptap'}.intersection(node.attrs.get('class', '').split()))


def _bind_posting_owner(part: dict[str, str], regions: list[Node]) -> list[Node]:
    owner = parse(part['html'])
    classes = owner.attrs.get('class', '').split()
    require(owner.tag == 'div' and 'lg:layout-x' in classes
            and any(value.startswith('[--recruitment-detail-cta-height:') for value in classes))
    require(comparison(owner.text(blocks=True)) == comparison(part['text']))
    bound = bind_regions(owner, regions)
    require([node for node in owner.walk() if _editor(node)] == [bound[3]])
    return bound


def extract(url: str, collected_at: str, parts: list[dict[str, str]]) -> Evidence:
    identity = URL.fullmatch(url)
    require(identity is not None and len(parts) in {5, 6})
    regions = [parse(part['html']) for part in parts[:5]]
    owner_verified = False
    if len(parts) == 6:
        try:
            regions = _bind_posting_owner(parts[5], regions)
            owner_verified = True
        except ValueError:
            # The slices remain useful for review, never for automatic saving.
            pass
    title, company, grid, prose, action = regions
    require(title.tag == 'h1' and company.tag in {'span', 'a', 'div'} and action.tag == 'button')

    require(not any(node.tag == 'a' for node in title.walk()))
    require(grid.tag == 'div' and 'grid' in grid.attrs.get('class', '').split()
            and prose.tag == 'div' and 'ProseMirror' in prose.attrs.get('class', '').split())
    company_text = owned_text(company, allow_links=company.tag == 'a')
    fields = [('title', owned_text(title), 'h1'), ('company', company_text, 'company')]
    if not owner_verified:
        fields.append(('unsupported_scope', 'posting owner not verified', 'capture'))
    button = owned_text(action)
    if button in {'지원 마감', '채용 마감', '접수 마감'}:
        fields.append(('application_action', button, '지원 버튼'))
    elif button in {'지원하기', '지원 하러가기', '지원하러 가기'}:
        fields.append(('application_action' if action.enabled() else 'disabled_action', button, '지원 버튼'))
    grid_text = []
    structural(grid)
    summaries = set()
    deadline_nodes = set()
    for row in grid.children:
        structural(row)
        require(row.tag == 'div' and [node.tag for node in row.children] == ['span', 'span']
                and not any(child.tag == 'a' for child in row.walk()))
        label, raw = map(owned_text, row.children)
        key = comparison(label)
        require(key in _FIELDS and key not in summaries)
        summaries.add(key)
        name = 'status' if key == '마감일' and comparison(raw) in {'마감', '종료', '지원 마감'} else _FIELDS[key]
        fields.append((name, raw, f'공고 요약/{label}'))
        if name == 'deadline' and (machine := deadline_time(row.children[1])) is not None:
            deadline_nodes.add(machine)
            fields.append(('deadline_machine', machine.attrs['datetime'], f'공고 요약/{label}/datetime'))
        grid_text.extend((label, raw))
    for node, label in ((title, '공고 제목'), (company, '기업명'), (grid, '공고 요약'),
                        (prose, '공고 요약'), (action, ' '.join(button.split()))):
        if not validate_scope(node, labels={node: label}, times=frozenset(deadline_nodes)):
            fields.append(('unsupported_scope', 'unaccounted metadata or presentation', label))
    structural(prose)
    grouped = []
    headings = set()
    nested_editor = any(node is not prose and _editor(node) for node in prose.walk())
    for node in (() if nested_editor else prose.children):
        if node.tag == 'h3':
            label = comparison(owned_text(node))
            require(label in _SECTIONS and label not in headings)
            headings.add(label)
            grouped.append((label, []))
        else:
            require(bool(grouped) and node.tag in {'p', 'div', 'ul', 'ol', 'blockquote'})
            grouped[-1][1].append(node)
    sections = [Section(label, _SECTIONS[label], '\n'.join(owned_text(node, blocks=True, allow_links=True) for node in nodes),
                        owned_blocks(*nodes)) for label, nodes in grouped]
    expected = [owned_text(title), company_text, '\n'.join(grid_text), owned_text(prose, blocks=True, allow_links=True), button]
    return compile_evidence(identity[1], url, collected_at, fields, sections,
                            matched=all(comparison(text) == comparison(part['text']) for text, part in zip(expected, parts)),
                            required_sections=_REQUIRED_SECTIONS)
