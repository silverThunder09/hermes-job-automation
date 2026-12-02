"""Extract evidence from the bounded public Jumpit main DOM."""
import re
from typing import Optional

from .posting_dom import (
    Node, deadline_time, one, owned_blocks, owned_text, parse, require, structural, validate_scope,
    value_outside_controls,
)
from .posting_evidence import Evidence, Section
from .posting_language import comparison, compile_evidence

PLATFORM = '점핏'
SOURCE = 'jumpit_public_browser'
URL = re.compile(r'https://jumpit\.saramin\.co\.kr/position/([0-9]{1,40})')
_SUMMARY = '포지션 경력/학력/마감일/근무지역 정보'
_DETAIL = '포지션 상세 정보'
_FIELDS = {'학력': 'education', '경력': 'experience', '마감일': 'deadline', '근무지역': 'location',
           '고용형태': 'employment', '모집상태': 'status', '접수상태': 'status', '채용상태': 'status'}
_SECTIONS = {'주요업무': 'duties', '자격요건': 'required', '우대사항': 'preferred', '기술스택': 'stack',
             '복지 및 혜택': 'other', '채용절차 및 기타 지원 유의사항': 'other'}
_REQUIRED_SECTIONS = frozenset({'주요업무', '자격요건', '채용절차 및 기타 지원 유의사항'})


def _rows(owner: Node):
    head, *rows = owner.children
    structural(owner)
    require(head.tag == 'h2')
    owned_text(head)
    seen = set()
    for row in rows:
        structural(row)
        require(row.tag == 'dl' and [node.tag for node in row.children] == ['dt', 'dd'])
        label, value = row.children
        name = comparison(owned_text(label))
        require(name not in seen)
        seen.add(name)
        yield name, value


def _address(node: Node) -> str:
    if not node.children:
        return owned_text(node)
    addresses = one(node.children)
    address = one(addresses.children)
    require(addresses.tag == 'ul' and address.tag == 'li' and address.evidence_usable())
    structural(node)
    structural(addresses)
    if address.children:
        actions = one(address.children)
        wrapper = one(actions.children)
        require(actions.tag == 'div' and actions.attrs.get('class') == 'btns' and wrapper.tag == 'div')
        structural(actions)
        structural(wrapper)
        require([child.tag for child in wrapper.children] == ['a', 'span', 'button'])
        link, separator, copy = wrapper.children
        require({child for child in wrapper.walk() if child.tag in {'a', 'button'}} == {link, copy})
        require(comparison(link.text()) == '지도보기' and comparison(separator.text()) == '·'
                and comparison(copy.text()) in {'', '주소복사'})
    return value_outside_controls(address, suffix_only=True)


def _supplemental(main: Node, header: Node, detail: Node, summary: Node,
                  posting_id: str) -> tuple[list[Node], list[Node], frozenset[Node]]:
    roots = {header, detail, summary}
    wrappers = set()
    for root in roots:
        node = root.parent
        while node is not None and node.tag:
            require(node.tag in {'main', 'div', 'article', 'section'})
            if node.tag in {'div', 'section'}:
                require(node.attrs.keys() <= {'class', 'style'})
            if node.tag == 'section' and node not in wrappers:
                # Only a common layout owner, never a separate vacancy section.
                require(roots.issubset(node.walk()))
            wrappers.add(node)
            node = node.parent
    require(not roots.intersection(wrappers))
    supplements = []
    unclassified = []

    def walk(node: Node) -> None:
        if node in roots:
            return
        if node in wrappers:
            structural(node)
            for child in node.children:
                walk(child)
            return
        if node.tag == 'aside' and node.attrs.get('aria-label') == '포지션정보 우측 메뉴':
            supplements.append(node)
            return
        # Known company information is not part of this vacancy's conditions.
        headings = {comparison(child.text()) for child in node.walk() if child.tag == 'h2'}
        require(node.tag == 'div' and headings in ({'개발자 인터뷰'}, {'기업/서비스 소개'}, {'기업 아티클'}))
        unclassified.append(node)

    walk(main)
    require(len(supplements) <= 1)
    publication_owners = {node for node in wrappers if node.tag == 'article'}
    if publication_owners:
        owner = one(publication_owners)
        require(owner.attrs.get('id') in {None, f'position-{posting_id}'})
        owned = set(owner.walk())
        require(roots.union(supplements) <= owned)
    return supplements, unclassified, frozenset(roots | wrappers | set(supplements))


def _application_action(aside: Node) -> list[Node]:
    direct = [node for node in aside.children if node.tag == 'button']
    if direct:
        require(len(direct) == 1)
        return direct
    for wrap in aside.children:
        if wrap.tag != 'div' or wrap.attrs.get('class') != 'wrap':
            continue
        contents = one(node for node in wrap.children if node.tag == 'div' and node.attrs.get('class') == 'contents')
        group = one(node for node in contents.children if node.tag == 'div'
                    and [child.tag for child in node.children] in (['button', 'div', 'ul'], ['button', 'ul']))
        structural(group)
        return group.children[:1]
    return []


def _rendered_omissions(nodes, header, actions, proof) -> frozenset[Node]:
    # Indices identify nodes, not strings: a duplicate label cannot prove which control was visible.
    button = one(actions)
    index = proof['visible_action']
    require(index is not None and index < len(nodes) and nodes[index] is button and button.visible())
    allowed = {}
    if len(header) == 4:
        # The entire extras region still contributes unsupported coverage, never source facts.
        badge = header[2].children
        if len(badge) == 1 and badge[0].tag == 'span' and not badge[0].children:
            allowed[badge[0]] = badge[0]
    group = button.parent.children
    if group[0] is button and group[-1].tag == 'ul':
        for item in group[-1].children:
            if item.tag != 'li' or [child.tag for child in item.children] != ['div', 'svg', 'span']:
                continue
            tip, _, caption = item.children
            if (tip.attrs.get('class') == 'ai_tooltip' and caption.text() == 'AI 면접 코치'
                    and len(tip.children) == 1 and tip.children[0].tag == 'div'):
                leaves = tip.children[0].children
                if (len(leaves) == 1 and leaves[0].tag == 'em' and not leaves[0].children
                        and leaves[0].text() == '면접 예상 질문' and tip.text() == '면접 예상 질문을 받아보세요!'):
                    # The observer tests display on this tooltip, which also owns the text after em.
                    allowed[leaves[0]] = tip
    if (len(group) == 3 and group[0] is button and group[1].tag == 'div' and group[2].tag == 'ul'
            and not group[1].children and group[1].attrs.keys() <= {'class'}
            and group[1].text() == button.text()):
        allowed[group[1]] = group[1]
    indices = proof['hidden_leaves']
    require(all(i < len(nodes) and nodes[i] in allowed for i in indices))
    return frozenset(allowed[nodes[i]] for i in indices)


def extract(url: str, collected_at: str, parts: list[dict[str, str]], *, rendering: Optional[dict] = None) -> Evidence:
    identity = URL.fullmatch(url)
    require(identity is not None and len(parts) == 1)
    main = parse(parts[0]['html'])
    require(main.tag == 'main' and main.visible())
    nodes = list(main.walk())
    title = one(node for node in nodes if node.tag == 'h1')
    require(title.parent is not None and not any(node.tag == 'a' for node in title.walk()))
    structural(title.parent)
    company = one(node for node in title.parent.children
                  if node.tag == 'a' and 'name' in node.attrs.get('class', '').split()
                  and node.attrs.get('href', '').startswith('/company/'))
    header = title.parent.children
    require(header[:2] == [title, company] and [node.tag for node in header[2:]] in ([], ['div', 'ul']))
    detail = one(node.parent for node in nodes if node.tag == 'h2' and comparison(node.text()) == _DETAIL)
    summary = one(node.parent for node in nodes if node.tag == 'h2' and comparison(node.text()) == _SUMMARY)
    require(detail is not summary and detail.visible() and summary.visible())
    fields = [('title', owned_text(title), 'h1'), ('company', owned_text(company, allow_links=True), 'company link')]
    for block in header[2:]:
        fields.append(('unsupported_scope', block.text(blocks=True), 'header extras'))
    sections = []
    stack = []
    verified_icons = set()
    deadline_nodes = set()

    for label, node in _rows(summary):
        require(label in _FIELDS)
        require(label == '근무지역' or not any(child.tag == 'a' for child in node.walk()))
        value = _address(node) if label == '근무지역' else owned_text(node)
        if label == '마감일' and comparison(value) in {'마감', '종료', '지원 마감'}:
            fields.append(('status', value, f'{_SUMMARY}/{label}'))
        else:
            fields.append((_FIELDS[label], value, f'{_SUMMARY}/{label}'))
            if label == '마감일' and (machine := deadline_time(node)) is not None:
                deadline_nodes.add(machine)
                fields.append(('deadline_machine', machine.attrs['datetime'], f'{_SUMMARY}/{label}/datetime'))
    for label, node in _rows(detail):
        pre = one(node.children)
        structural(node)
        require(pre.tag == 'pre' and label in _SECTIONS)
        if label == '기술스택' and pre.children:
            structural(pre)
            require(pre.evidence_usable())
            for chip in pre.children:
                require(chip.tag == 'div' and chip.evidence_usable() and len(chip.children) <= 1)
                raw = value_outside_controls(chip)
                require(all(icon.tag == 'img' and icon.attrs.get('alt') == raw and icon.visible() for icon in chip.children))
                verified_icons.update(chip.children)
                stack.append(raw)
            text = '\n'.join(stack)
            blocks = ()
        else:
            text = owned_text(pre, blocks=True, allow_links=True)
            blocks = owned_blocks(pre)
        sections.append(Section(label, _SECTIONS[label], text, blocks))

    supplements, unclassified, owners = _supplemental(main, title.parent, detail, summary, identity[1])
    scope_labels = {detail: _DETAIL, summary: _SUMMARY}
    observed_actions = []
    for node in unclassified:
        fields.append(('unsupported_scope', node.text(blocks=True), 'supplemental DOM'))
    for aside in supplements:
        scope_labels[aside] = '포지션정보 우측 메뉴'
        actions = _application_action(aside)
        observed_actions.extend(actions)
        if {node for node in aside.walk() if node.tag == 'button'} != set(actions):
            fields.append(('unsupported_scope', 'unaccounted buttons', 'application area'))
        for button in (item for item in actions if item.visible()):
            status = owned_text(button)
            scope_labels[button] = ' '.join(status.split())
            if status == '지원 마감':
                fields.append(('application_action', status, '지원 버튼'))
            elif status == '지원하기':
                fields.append(('application_action' if button.enabled() else 'disabled_action', status, '지원 버튼'))
        sections.append(Section('포지션정보 우측 메뉴', 'supplemental', aside.text(blocks=True).strip(), owned_blocks(aside)))
    if not validate_scope(main, labels=scope_labels, owners=owners, auxiliary=frozenset(unclassified),
                          images=frozenset(verified_icons), times=frozenset(deadline_nodes)):
        fields.append(('unsupported_scope', 'unaccounted metadata or presentation', 'capture'))
    omitted = _rendered_omissions(nodes, header, observed_actions, rendering) if rendering is not None else frozenset()
    return compile_evidence(identity[1], url, collected_at, fields, sections,
                            matched=comparison(main.text(blocks=True, omitted=omitted)) == comparison(parts[0]['text']),
                            required_sections=_REQUIRED_SECTIONS, stack=tuple(stack))
