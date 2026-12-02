"""Bounded inert replay of the supported outerHTML subset, not a renderer."""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
from typing import Iterator, Optional, Union

from .posting_evidence import TextBlock


BLOCKS = {'main', 'section', 'article', 'header', 'footer', 'aside', 'div', 'dl', 'dt', 'dd', 'ul', 'ol',
          'li', 'p', 'pre', 'br', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote'}
VOID = {'br', 'hr', 'img', 'wbr'}
SVG = {'svg', 'g', 'defs', 'clippath', 'path', 'circle', 'rect', 'line', 'polyline', 'polygon'}
_SVG_GEOMETRY_ATTRS = frozenset('aria-hidden class clip-path clip-rule cx cy d fill fill-rule height id points r rx ry '
                                'stroke stroke-linecap stroke-linejoin stroke-width transform viewbox width x x1 x2 '
                                'xmlns y y1 y2'.split())
INLINE = {'a', 'span', 'small', 'em', 'strong', 'b', 'i', 'u', 'code', 'time'}
TAGS = BLOCKS | VOID | SVG | INLINE | {'button'}
_NATIVE_OWNERS = {'main', 'article', 'aside', 'header', 'footer', 'section'}
_DISPLAY_STYLE = re.compile(r'display\s*:\s*(inline|inline-block|block|inline-flex|flex|inline-grid|grid)', re.I)
_LAYOUT_CLASSES = {'block', 'inline-block', 'flex', 'inline-flex', 'grid', 'inline-grid', 'contents',
                   'flow-root', 'list-item', 'table', 'inline-table', 'table-cell', 'table-row'}
_DISCRETE_CHILD_LAYOUTS = {'flex', 'inline-flex', 'grid', 'inline-grid', 'contents'}
_COMMON_ATTRS = frozenset({'aria-hidden', 'aria-label', 'class', 'id', 'style', 'title'})
_ELEMENT_ATTRS = {
    'a': {'href', 'rel', 'target'},
    'button': {'aria-disabled', 'disabled', 'type'},
    'img': {'alt', 'decoding', 'height', 'loading', 'src', 'width'},
    'time': {'datetime'},
}


def require(condition: bool) -> None:
    if not condition:
        raise ValueError('Unsupported posting DOM.')


def _utility_classes(classes: str) -> set[str]:
    return {name.rsplit(':', 1)[-1].strip('!') for name in classes.split()}


@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    parent: Optional['Node'] = None
    content: list[Union[str, 'Node']] = field(default_factory=list)

    @property
    def children(self) -> list['Node']:
        return [node for node in self.content if isinstance(node, Node)]

    def walk(self) -> Iterator['Node']:
        yield self
        for child in self.children:
            yield from child.walk()

    def hidden(self) -> bool:
        classes = _utility_classes(self.attrs.get('class', ''))
        style = self.attrs.get('style', '')
        return ('hidden' in self.attrs or 'inert' in self.attrs
                or any(name in classes for name in ('hidden', 'invisible', 'sr-only', 'opacity-0', 'd-none'))
                or re.search(r'(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\s|;|$))',
                             style, re.I) is not None)

    def visible(self) -> bool:
        return not self.hidden() and (self.parent is None or self.parent.visible())

    def evidence_usable(self) -> bool:
        return (self.eligible_visibility() and self.description_agrees() and not self.hidden()
                and self.attrs.get('aria-hidden', '').strip().lower() != 'true'
                and (self.parent is None or self.parent.evidence_usable()))

    def description_agrees(self) -> bool:
        # A title is safe only as a duplicate of independently displayed text.
        title = self.attrs.get('title', '').split()
        return not title or title == self.text(blocks=True).split()

    def eligible_visibility(self) -> bool:
        """No styles with unverified visual effect can establish a source fact."""
        return (all(_DISPLAY_STYLE.fullmatch(item) or re.fullmatch(r'opacity\s*:\s*1', item, re.I)
                    for item in self.style_declarations())
                and not any(part.startswith(('opacity-', 'invisible', 'hidden')) and part != 'opacity-100'
                            for part in _utility_classes(self.attrs.get('class', ''))))

    def style_declarations(self) -> Iterator[str]:
        return (item for item in map(str.strip, self.attrs.get('style', '').split(';')) if item)

    def layout_modes(self) -> set[str]:
        declared = {match[1].lower() for item in self.style_declarations() if (match := _DISPLAY_STYLE.fullmatch(item))}
        utilities = _utility_classes(self.attrs.get('class', ''))
        return declared | (utilities & _LAYOUT_CLASSES)

    def text_boundary(self) -> bool:
        return self.tag in BLOCKS or bool(self.layout_modes() - {'inline'})

    def text_flow(self) -> Iterator[Optional[Union[str, 'Node']]]:
        """Yield None at the boundaries of separately laid-out children."""
        discrete = bool(self.layout_modes() & _DISCRETE_CHILD_LAYOUTS)
        for item in self.content:
            if discrete and isinstance(item, Node):
                yield None
                yield item
                yield None
            else:
                yield item

    def enabled(self) -> bool:
        return ('disabled' not in self.attrs and not self.hidden()
                and not any(self.attrs.get(key, '').strip().lower() == 'true' for key in ('aria-disabled', 'aria-hidden'))
                and not re.search(r'pointer-events\s*:\s*none\b', self.attrs.get('style', ''), re.I)
                and 'pointer-events-none' not in _utility_classes(self.attrs.get('class', ''))
                and (self.parent is None or self.parent.enabled()))

    def text(self, *, blocks=False, omitted: frozenset['Node'] = frozenset()) -> str:
        if self in omitted:
            return ''
        if self.tag in SVG or self.hidden():
            return '\n' if blocks and self.tag == 'svg' and not self.hidden() else ''
        flow = self.text_flow() if blocks else self.content
        text = ''.join('\n' if item is None else item if isinstance(item, str) else item.text(blocks=blocks, omitted=omitted)
                       for item in flow)
        return f'\n{text}\n' if blocks and self.text_boundary() else text


def one(nodes) -> Node:
    choices = list(nodes)
    require(len(choices) == 1)
    return choices[0]


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack = [Node('')]
        self.count = 0

    def error(self, _message: str) -> None:
        # Python 3.9's markup parser calls this hook for invalid declarations.
        raise ValueError('Unsupported posting DOM.')

    def handle_starttag(self, tag, attrs):
        self.count += 1
        require(tag in TAGS and self.count <= 4096 and len(self.stack) <= 64 and len(attrs) <= 36)
        parent = self.stack[-1]
        require(not (parent.tag in SVG and tag not in SVG - {'svg'}))
        require(tag not in SVG - {'svg'} or parent.tag in SVG)
        require(all(not name.startswith('on') and name not in {'srcdoc', 'contenteditable'} for name, _ in attrs))
        attributes = {name: value or '' for name, value in attrs}
        require(len(attributes) == len(attrs))
        # Text-only replay cannot treat a withdrawn field as affirmative.
        require(not re.search(r'\bline-through\b', attributes.get('style', ''), re.I)
                and 'line-through' not in _utility_classes(attributes.get('class', '')))
        item = Node(tag, attributes, parent)
        parent.content.append(item)
        if tag not in VOID:
            self.stack.append(item)

    def handle_startendtag(self, tag, attrs):
        require(tag in VOID)
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        require(len(self.stack) > 1 and self.stack[-1].tag == tag)
        self.stack.pop()

    def handle_data(self, data):
        require(self.stack[-1].tag not in SVG or not data.strip())
        self.stack[-1].content.append(data)

    def handle_comment(self, data):
        require(data in {'', ' ', '$', '/$'})

    def handle_decl(self, decl):
        raise ValueError('Unsupported posting DOM.')

    unknown_decl = handle_decl
    handle_pi = handle_decl


def parse(html: str) -> Node:
    tree = _Tree()
    try:
        tree.feed(html)
        tree.close()
    except AssertionError:
        # HTMLParser rejects some malformed declarations with AssertionError.
        raise ValueError('Unsupported posting DOM.') from None
    require(len(tree.stack) == 1)
    root = tree.stack[0]
    structural(root)
    return one(root.children)


def structural(node: Node) -> None:
    require(not any(isinstance(item, str) and item.strip() for item in node.content))


def bind_regions(owner: Node, regions: list[Node]) -> list[Node]:
    """Bind exact, distinct slices to one owned DOM without dropping siblings."""
    signatures: dict[Node, tuple] = {}

    def signature(node: Node) -> tuple:
        value = (node.tag, tuple(sorted(node.attrs.items())),
                 tuple(signature(item) if isinstance(item, Node) else item for item in node.content))
        signatures[node] = value
        return value

    indices = {signature(node): index for index, node in enumerate(regions)}
    require(len(indices) == len(regions))
    signatures.clear()
    signature(owner)
    bound: dict[int, Node] = {}
    for node, value in signatures.items():
        index = indices.get(value)
        if index is not None:
            require(index not in bound)
            bound[index] = node
    require(len(bound) == len(regions))
    accounted: set[Node] = set()
    roots = set(bound.values())

    def visit(node: Node) -> None:
        if node in roots:
            accounted.add(node)
            return
        # Unassigned nodes are only transparent layout, not hidden payload,
        # semantic markup, controls, or additional content.
        require(node.tag == 'div' and node.children and node.evidence_usable()
                and node.attrs.keys() <= {'class', 'style'})
        structural(node)
        for child in node.children:
            visit(child)

    visit(owner)
    require(accounted == roots)
    return [bound[index] for index in range(len(regions))]


def _is_decorative_svg(root: Node) -> bool:
    return (root.tag == 'svg' and all(node.tag in SVG and node.attrs.keys() <= _SVG_GEOMETRY_ATTRS
            and node.attrs.get('aria-hidden', 'true') == 'true'
            and all(isinstance(item, Node) or not item.strip() for item in node.content) for node in root.walk()))


def deadline_time(value: Node) -> Optional[Node]:
    """A machine-readable date must own the entire dedicated display value."""
    children = value.children
    if len(children) == 1 and children[0].tag == 'time':
        child = children[0]
        if ('datetime' in child.attrs and not child.children
                and not any(isinstance(item, str) and item.strip() for item in value.content)):
            return child
    return None


def _metadata_accounted(node: Node, images: frozenset[Node], times: frozenset[Node]) -> bool:
    """Only modeled attributes can be inert; modeled values must agree."""
    return (node.attrs.keys() <= (_COMMON_ATTRS | _ELEMENT_ATTRS.get(node.tag, set()))
            and node.eligible_visibility() and not node.hidden()
            and node.attrs.get('aria-hidden', 'false') == 'false'
            and node.attrs.get('aria-disabled', 'false') in {'true', 'false'}
            and node.description_agrees() and (node.tag != 'img' or node in images)
            and (node.tag != 'time' or node in times))


def validate_scope(root: Node, *, labels: dict[Node, str], owners: frozenset[Node] = frozenset(),
                   auxiliary: frozenset[Node] = frozenset(), images: frozenset[Node] = frozenset(),
                   times: frozenset[Node] = frozenset()) -> bool:
    """Every semantic owner in the captured region must be accounted for.

    A caller may omit known auxiliary subtrees only when they are recorded as
    unsupported coverage and never used to establish eligibility. Return
    whether every element's metadata and presentation are accounted for.
    """
    if root in auxiliary:
        return True
    if root.tag in SVG:
        return _is_decorative_svg(root)
    require(root.tag not in _NATIVE_OWNERS or root in owners)
    require(not {'role', 'itemprop', 'itemscope', 'itemref'}.intersection(root.attrs))
    aria = {name for name in root.attrs if name.startswith('aria-')}
    require(aria <= {'aria-label', 'aria-hidden'} or (root.tag == 'button' and
                                                    aria <= {'aria-label', 'aria-hidden', 'aria-disabled'}))
    label = root.attrs.get('aria-label')
    require(label is None or ' '.join(label.split()) == labels.get(root))
    accounted = _metadata_accounted(root, images, times)
    for child in root.children:
        child_accounted = validate_scope(child, labels=labels, owners=owners, auxiliary=auxiliary,
                                         images=images, times=times)
        accounted = accounted and child_accounted
    return accounted


def owned_text(node: Node, *, blocks: bool = False, allow_links: bool = False) -> str:
    """Read one verified text run, or explicitly keep the boundaries of prose."""
    require(node.evidence_usable())
    for child in node.walk():
        require(child.description_agrees())
        if child.tag not in SVG:
            require(child.eligible_visibility() and not child.hidden()
                    and child.tag not in {'img', 'blockquote', 'code'}
                    and (child.tag != 'a' or allow_links)
                    and (child.tag != 'button' or child is node)
                    and (blocks or child is node or child.tag in INLINE)
                    and child.attrs.get('aria-hidden', '').strip().lower() != 'true')
    text = node.text(blocks=True)
    return text.strip() if blocks else _one_text_run(text)


def _one_text_run(text: str) -> str:
    value = text.strip()
    require(len(value.splitlines()) <= 1)
    return value


def value_outside_controls(node: Node, *, suffix_only: bool = False) -> str:
    """Read direct text without joining across caller-validated decorative children."""
    if suffix_only:
        seen_control = False
        for item in node.content:
            if isinstance(item, Node):
                seen_control = True
            elif seen_control:
                require(not item.strip())
    return _one_text_run(''.join(item if isinstance(item, str) else '\n' for item in node.content))


def owned_blocks(*nodes: Node) -> tuple[TextBlock, ...]:
    """Keep block, layout and anchor boundaries, independently of text parity.

    Newlines are hard within pre or at br; ordinary text-node whitespace is
    only a wrap. A link is never concatenated to its surrounding prose.
    """
    result: list[TextBlock] = []
    pending: list[str] = []
    sequence = 0

    def flush(owner: int) -> None:
        text = ''.join(pending).strip()
        if text:
            result.append(TextBlock(text, owner))
        pending.clear()

    def visit(node: Node, owner: int, pre: bool) -> None:
        nonlocal sequence
        if node.tag in SVG or node.hidden():
            if node.tag == 'svg' and not node.hidden():
                flush(owner)
                sequence += 1
            return
        if node.tag == 'a':
            flush(owner)
            result.append(TextBlock(node.text().strip(), owner, node.attrs.get('href', '')))
            return
        if node.tag in {'br', 'hr'}:
            flush(owner)
            if node.tag == 'hr':
                # A topic break is not a line wrap within the same statement.
                sequence += 1
            return
        boundary = node.text_boundary()
        if boundary:
            flush(owner)
            sequence += 1
            owner = sequence
        pre = pre or node.tag == 'pre'
        for item in node.text_flow():
            if item is None:
                flush(owner)
                sequence += 1
                owner = sequence
            elif isinstance(item, Node):
                previous_sequence = sequence
                visit(item, owner, pre)
                if sequence != previous_sequence:
                    # A nested layout boundary also separates its parent's
                    # text runs, even if the nested node has no text of its own.
                    sequence += 1
                    owner = sequence
            elif pre:
                for index, line in enumerate(re.split(r'\r\n|\n|\r', item)):
                    if index:
                        flush(owner)
                    pending.append(line)
            else:
                pending.append(item)
        if boundary:
            flush(owner)

    for node in nodes:
        visit(node, 0, False)
        flush(0)
    return tuple(result)
