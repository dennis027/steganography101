"""Hash-set import, lookup and evidence matching.

Matching is exact SHA-256 equality only: a match says the bytes are identical to a listed file,
and nothing about similar or modified files. Known-good matches are recorded silently; known-bad
and watch-list matches alert the case leads.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.audit import services as audit
from apps.common.errors import ApiProblem

from .models import HashEntry, HashMatch, HashSet, HashSetCategory

log = logging.getLogger(__name__)

_LINE = re.compile(r"^\s*\"?([0-9a-fA-F]{64})\"?(?:[\s,;*|]+(.*))?$")
_OTHER_HEX = re.compile(r"^\s*\"?([0-9a-fA-F]{32}|[0-9a-fA-F]{40}|[0-9a-fA-F]{128})\"?(?:[\s,;*|]|$)")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 5000


@dataclass
class ImportResult:
    lines: int = 0
    parsed: int = 0
    added: int = 0
    duplicates: int = 0
    invalid: int = 0
    other_algorithms: int = 0
    invalid_lines: list[int] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def parse(text: str, max_lines: int) -> tuple[dict[str, str], ImportResult]:
    """SHA-256 -> label from sha256sum output, CSV or one hash per line. Blank and # lines skip."""
    out: dict[str, str] = {}
    res = ImportResult()
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        res.lines += 1
        if res.lines > max_lines:
            raise ApiProblem("LIMIT_EXCEEDED", "Too many lines",
                             f"Import at most {max_lines} lines at a time.", 413)
        m = _LINE.match(line)
        if m:
            label = (m.group(2) or "").strip().strip('"').strip()[:200]
            out.setdefault(m.group(1).lower(), label)
            res.parsed += 1
        elif _OTHER_HEX.match(line):
            res.other_algorithms += 1
        elif n > 1 or "sha" not in line.lower():  # a CSV header on line 1 is not an error
            res.invalid += 1
            if len(res.invalid_lines) < 10:
                res.invalid_lines.append(n)
    return out, res


def import_entries(request: Any, hs: HashSet, text: str) -> ImportResult:
    entries, res = parse(text, settings.UMBRA_HASHSET_MAX_IMPORT_LINES)
    if not entries:
        return res
    with transaction.atomic():
        hs = HashSet.objects.select_for_update().get(pk=hs.pk)
        existing: set[str] = set()
        keys = list(entries)
        for i in range(0, len(keys), CHUNK):
            existing.update(HashEntry.objects.filter(hashset=hs, sha256__in=keys[i:i + CHUNK])
                            .values_list("sha256", flat=True))
        new = [k for k in keys if k not in existing]
        if hs.entry_count + len(new) > settings.UMBRA_HASHSET_MAX_ENTRIES:
            raise ApiProblem("LIMIT_EXCEEDED", "Hash set too large",
                             f"A hash set holds at most {settings.UMBRA_HASHSET_MAX_ENTRIES} "
                             "entries.", 413)
        for i in range(0, len(new), CHUNK):
            HashEntry.objects.bulk_create(
                [HashEntry(hashset=hs, sha256=k, label=entries[k]) for k in new[i:i + CHUNK]],
                ignore_conflicts=True)
        hs.entry_count = HashEntry.objects.filter(hashset=hs).count()
        hs.save(update_fields=["entry_count", "updated_at"])
        res.added = len(new)
        res.duplicates = res.parsed - len(new)
        hs_id = str(hs.id)
        transaction.on_commit(lambda: _dispatch_rescan(hs_id))
    audit.record("hashset.import", request=request, object_type="hashset", object_id=hs.id,
                 details={"hashset": hs.name, "count": res.added,
                          "reason": f"{res.invalid} invalid, {res.duplicates} duplicate"})
    return res


def _dispatch_rescan(hashset_id: str) -> None:
    from .tasks import rescan_hashset

    try:
        rescan_hashset.delay(hashset_id)
    except Exception:  # broker down: the next import or registration still matches
        log.exception("could not queue hash-set rescan", extra={"hashset_id": hashset_id})


def lookup(shas: Iterable[str]) -> dict[str, list[dict[str, Any]]]:
    """Active hash sets listing each SHA-256 (lower-case hex)."""
    wanted = sorted({s.lower() for s in shas if SHA256.match(s.lower())})
    found: dict[str, list[dict[str, Any]]] = {}
    for i in range(0, len(wanted), CHUNK):
        rows = (HashEntry.objects.filter(sha256__in=wanted[i:i + CHUNK], hashset__active=True)
                .select_related("hashset").order_by("hashset__name"))
        for e in rows:
            found.setdefault(e.sha256, []).append(match_payload(e.hashset, e.label))
    return found


def match_payload(hs: HashSet, label: str) -> dict[str, Any]:
    return {"hashset_id": str(hs.id), "hashset": hs.name, "category": hs.category, "label": label}


def _record(hs: HashSet, item: Any, label: str) -> bool:
    """Create the match and alert the case leads. False when it already existed."""
    from apps.cases.models import CaseMember, CaseRole
    from apps.notifications.models import NotificationLevel
    from apps.notifications.services import notify_many

    m, created = HashMatch.objects.get_or_create(
        hashset=hs, evidence_item=item, defaults={"sha256": item.registered_sha256, "label": label})
    if not created:
        return False
    from apps.accounts.system import system_user

    audit.record("hashset.match", object_type="evidence", object_id=item.id,
                 actor=system_user(), details={"hashset": hs.name, "kind": hs.category,
                                      "evidence_number": item.evidence_number,
                                      "case_number": item.case.case_number,
                                      "sha256": item.registered_sha256})
    if hs.category != HashSetCategory.KNOWN_GOOD:
        members = [m.user for m in CaseMember.objects.filter(case=item.case, role_in_case__in=(
            CaseRole.LEAD, CaseRole.ANALYST)).select_related("user")]
        bad = hs.category == HashSetCategory.KNOWN_BAD
        try:
            notify_many(members, f"{item.evidence_number} matches hash set {hs.name}",
                        body=(f"{'Known-bad' if bad else 'Watch-list'} match"
                              f"{': ' + label if label else ''} · case {item.case.case_number}"),
                        link=f"/evidence/{item.id}", category="hashset",
                        level=NotificationLevel.CRITICAL if bad else NotificationLevel.WARNING,
                        dedupe_key=f"hm:{hs.id}:{item.id}")
        except Exception:  # an alert must never undo the match record
            log.exception("hash-set notification failed")
    return True


def match_evidence(item: Any) -> int:
    """Check one evidence item against every active set (called at registration)."""
    rows = (HashEntry.objects.filter(sha256=item.registered_sha256, hashset__active=True)
            .select_related("hashset"))
    return sum(_record(e.hashset, item, e.label) for e in rows)


def rescan(hashset_id: str) -> int:
    """Match every existing evidence item against one set (after an import or reactivation)."""
    from apps.cases.models import EvidenceItem

    hs = HashSet.objects.filter(pk=hashset_id, active=True).first()
    if hs is None:
        return 0
    labels = dict(HashEntry.objects.filter(hashset=hs).filter(
        sha256__in=EvidenceItem.objects.values("registered_sha256")).values_list("sha256", "label"))
    if not labels:
        return 0
    items = (EvidenceItem.objects.filter(registered_sha256__in=list(labels))
             .exclude(Q(hash_matches__hashset=hs)).select_related("case"))
    return sum(_record(hs, it, labels[it.registered_sha256]) for it in items)
