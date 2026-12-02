"""Site-independent facts and the offline eligibility review policy."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional


# The diagnostic accepts modern captures only. Fixed KST avoids a timezone
# database lookup, including a user-configured PYTHONTZPATH, during inspection.
_KST = timezone(timedelta(hours=9), 'KST')


@dataclass(frozen=True)
class Observation:
    field: str
    raw: str
    section: str
    url: str
    observed_at: str
    value: Optional[str]
    block_index: Optional[int] = None
    verified: bool = True


@dataclass(frozen=True)
class TextBlock:
    text: str
    owner: int
    href: Optional[str] = None


@dataclass(frozen=True)
class Section:
    label: str
    kind: str
    text: str
    blocks: tuple[TextBlock, ...] = ()


@dataclass(frozen=True)
class Evidence:
    posting_id: str
    url: str
    observed_at: str
    observations: tuple[Observation, ...] = ()
    sections: tuple[Section, ...] = ()

    def field(self, name: str) -> tuple[str, Optional[str]]:
        """Resolve verified evidence. Body hints can veto, never create a fact."""
        observations = [item for item in self.observations if item.field == name]
        verified = {item.value for item in observations if item.verified}
        known = verified - {None}
        if len(known) > 1 or (known and any(item.value is not None and item.value not in known for item in observations)):
            return 'conflict', None
        if len(known) == 1 and all(item.value is not None for item in observations):
            return 'confirmed', next(iter(known))
        return 'unknown', None

    @property
    def technologies(self) -> tuple[str, ...]:
        return tuple(name for name in ('Java', 'Spring') if self.field(name)[1] == 'used')


@dataclass(frozen=True)
class Assessment:
    status: str
    reasons: tuple[str, ...]
    evidence: Evidence


def assess(evidence: Evidence, current: datetime) -> Assessment:
    if current.utcoffset() is None:
        raise ValueError('Qualification time must be timezone-aware.')
    current = current.astimezone(_KST)
    checks = {'capture': {'matched'}, 'coverage': {'complete'}, 'title': None, 'company': None,
              'status': {'open'}, 'application_action': {'open'},
              'deadline': None, 'location': None, 'employment': {'permanent', 'intern'},
              'education': {'any', 'high_school'}, 'experience': {'entry'}, 'role': {'backend'},
              'qualifications': {'present'}}
    holds = []
    exclusions = []
    for name, acceptable in checks.items():
        state, value = evidence.field(name)
        if state != 'confirmed':
            holds.append(f'{name}:{state}')
        elif acceptable is not None and value not in acceptable:
            exclusions.append(name)
    _, location = evidence.field('location')
    if location and location.split()[0] not in {'서울', '경기', '인천'}:
        exclusions.append('location')
    _, deadline = evidence.field('deadline')
    if not deadline or deadline == 'rolling':
        passed = False
    elif 'T' in deadline:
        passed = datetime.fromisoformat(deadline) <= current.replace(tzinfo=None)
    else:
        passed = date.fromisoformat(deadline) < current.date()
    if passed:
        if evidence.field('status')[1] == 'open':
            holds.append('status_deadline:conflict')
        else:
            exclusions.append('deadline')
    # A confirmed closed button can coexist with an advertised future or
    # rolling deadline (for example, when hiring ended early).

    technologies = tuple(evidence.field(name) for name in ('Java', 'Spring'))
    if any(state == 'conflict' for state, _ in technologies):
        holds.append('technology:conflict')
    elif all(value == 'not_used' for _, value in technologies):
        exclusions.append('technology')
    elif not evidence.technologies:
        holds.append('technology:unknown')
    if holds:
        return Assessment('review', tuple(holds + exclusions), evidence)
    return Assessment('excluded' if exclusions else 'match', tuple(exclusions), evidence)
