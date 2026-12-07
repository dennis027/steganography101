"""Phase 12: retention sweeper: expired payloads, shared blobs, orphans, temp files."""

import os
import time
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLogEntry
from apps.media_store import services, storage
from apps.media_store.models import FileRole
from apps.media_store.sweeper import sweep


def _age(path, seconds=7200):
    t = time.time() - seconds
    os.utime(path, (t, t))


@pytest.mark.django_db
def test_expired_payload_bytes_are_deleted_row_kept(users, client_for):
    f = services.store(os.urandom(256), role=FileRole.EXTRACTED_PAYLOAD, user=users["operator"],
                       retention=timedelta(hours=1))
    path = storage.blob_path(f.sha256)
    assert sweep().blobs_deleted == 0 and path.exists()  # not yet expired

    res = sweep(now=timezone.now() + timedelta(hours=2))
    assert res.blobs_deleted == 1 and res.expired_rows == 1 and not path.exists()
    f.refresh_from_db()
    assert f.purged_at is not None
    assert AuditLogEntry.objects.filter(action="store.sweep").exists()
    r = client_for("operator").get(f"/api/v1/files/{f.id}/download")
    assert r.status_code == 410
    again = sweep(now=timezone.now() + timedelta(hours=3))
    assert again.expired_rows == 0 and again.blobs_deleted == 0  # idempotent


@pytest.mark.django_db
def test_blob_shared_with_live_row_is_kept(users):
    data = os.urandom(300)
    services.store(data, role=FileRole.ORIGINAL_UPLOAD, user=users["investigator"])  # no retention
    p = services.store(data, role=FileRole.EXTRACTED_PAYLOAD, user=users["operator"],
                       retention=timedelta(hours=1))
    res = sweep(now=timezone.now() + timedelta(hours=2))
    assert res.blobs_kept_shared == 1 and res.blobs_deleted == 0
    assert storage.blob_path(p.sha256).exists()


@pytest.mark.django_db
def test_orphans_and_temp_files_respect_grace(users):
    orphan = storage.put_bytes(os.urandom(128))  # blob without a row
    fresh = storage.put_bytes(os.urandom(128))
    tmp = storage.blob_path(orphan).parent / ".incoming-abc"
    tmp.write_bytes(b"partial")
    _age(storage.blob_path(orphan))
    _age(tmp)
    dry = sweep(dry_run=True)
    assert dry.orphans_deleted >= 1 and storage.blob_path(orphan).exists()
    res = sweep()
    assert not storage.blob_path(orphan).exists() and not tmp.exists()
    assert storage.blob_path(fresh).exists()  # inside the grace period
    assert res.temp_deleted >= 1


@pytest.mark.django_db
def test_evidence_is_never_swept(users):
    kept = services.store(os.urandom(64), role=FileRole.ORIGINAL_UPLOAD, user=users["investigator"])
    _age(storage.blob_path(kept.sha256))
    sweep(now=timezone.now() + timedelta(days=3650))
    assert storage.blob_path(kept.sha256).exists()
