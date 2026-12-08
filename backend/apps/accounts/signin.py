"""Sign-in monitoring: known devices, new-device alerts and brute-force alerts.

* A successful sign-in from a browser/network combination the user has not used before
  notifies the user (not on their very first sign-in).
* An account lock-out notifies the user and every administrator.
* Many failed sign-ins from one IP address within a short window (whatever the usernames tried)
  notify administrators once per hour per address.

No password or code is ever recorded; the alert text holds only the browser label and IP.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import re
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import LoginDevice, Role, User

log = logging.getLogger(__name__)

# Order matters: more specific tokens first (Edge and headless Chrome also contain "Chrome/").
_BROWSERS = [("Headless Chrome", r"HeadlessChrome/"), ("Edge", r"Edg/"), ("Opera", r"OPR/"),
             ("Brave", r"Brave"), ("Firefox", r"Firefox/"), ("Chrome", r"Chrome/|CriOS/"),
             ("Safari", r"Version/.*Safari/"), ("curl", r"^curl/"),
             ("Python", r"python-requests|aiohttp|Python-urllib|httpx")]
_SYSTEMS = [("Android", r"Android"), ("iOS", r"iPhone|iPad|iPod"), ("Windows", r"Windows NT"),
            ("macOS", r"Mac OS X|Macintosh"), ("ChromeOS", r"CrOS"), ("Linux", r"Linux|X11")]


def describe(user_agent: str) -> str:
    """Coarse 'Browser on OS' label for display and fingerprinting."""
    ua = user_agent or ""
    browser = next((n for n, rx in _BROWSERS if re.search(rx, ua)), "Unknown browser")
    system = next((n for n, rx in _SYSTEMS if re.search(rx, ua)), "")
    return f"{browser} on {system}" if system else browser


def network_of(ip: str | None) -> str:
    if not ip:
        return ""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ""
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def fingerprint(label: str, network: str) -> str:
    return hashlib.sha256(f"{label}|{network}".encode()).hexdigest()


def _ip(request: Any) -> str | None:
    from apps.common.permissions import client_ip

    return client_ip(request)


def record_success(request: Any, user: User) -> LoginDevice | None:
    """Remember the device; alert the user when it is new (but not on the first ever sign-in)."""
    from apps.notifications.models import NotificationLevel
    from apps.notifications.services import notify

    ip = _ip(request)
    label = describe(request.META.get("HTTP_USER_AGENT", ""))
    net = network_of(ip)
    fp = fingerprint(label, net)
    try:
        with transaction.atomic():
            had_devices = LoginDevice.objects.filter(user=user).exists()
            dev, created = LoginDevice.objects.get_or_create(
                user=user, fingerprint=fp,
                defaults={"label": label, "network": net, "last_ip": ip})
            if not created:
                LoginDevice.objects.filter(pk=dev.pk).update(
                    last_seen_at=timezone.now(), last_ip=ip, sign_ins=dev.sign_ins + 1)
    except IntegrityError:  # two simultaneous first sign-ins from the same device
        return None
    if created and had_devices:
        try:
            notify(user, "New sign-in to your account",
                   body=f"{label} from {ip or 'an unknown address'}. If this was not you, change your "
                        "password and sign out other sessions in My Account.",
                   link="/account?tab=activity", category="security",
                   level=NotificationLevel.WARNING, dedupe_key=f"dev:{dev.pk}")
        except Exception:  # never block a sign-in on an alert
            log.exception("new-device notification failed")
    return dev


def account_locked(request: Any, user: User) -> None:
    from apps.notifications.models import NotificationLevel
    from apps.notifications.services import notify, notify_many

    ip = _ip(request) or "an unknown address"
    minutes = settings.UMBRA_LOGIN_LOCKOUT_SECONDS // 60
    stamp = timezone.now().strftime("%Y%m%d%H%M")
    try:
        notify(user, "Your account was locked",
               body=f"Too many failed sign-in attempts (last from {ip}). It unlocks in about "
                    f"{minutes} minutes. If this was not you, tell an administrator.",
               link="/account?tab=activity", category="security",
               level=NotificationLevel.CRITICAL, dedupe_key=f"lock:{stamp}")
        admins = User.objects.filter(roles__role=Role.ADMIN, is_active=True).exclude(pk=user.pk)
        notify_many(admins.distinct(), f"Account {user.username} locked after failed sign-ins",
                    body=f"Last attempt from {ip}.", link="/audit", category="security",
                    level=NotificationLevel.WARNING, dedupe_key=f"lock:{user.pk}:{stamp}")
    except Exception:
        log.exception("lock-out notification failed")


def failed_attempt(request: Any) -> int:
    """Count failures per client IP; alert admins once per hour above the threshold."""
    from apps.notifications.models import NotificationLevel
    from apps.notifications.services import notify_many

    ip = _ip(request)
    if not ip:
        return 0
    key = f"signin-fail:{ip}"
    window = settings.UMBRA_LOGIN_IP_ALERT_WINDOW_SECONDS
    try:
        cache.add(key, 0, timeout=window)
        n = int(cache.incr(key))
    except Exception:  # cache unavailable: alerting is best effort
        return 0
    if n == settings.UMBRA_LOGIN_IP_ALERT_THRESHOLD:
        hour = timezone.now().strftime("%Y%m%d%H")
        admins = User.objects.filter(roles__role=Role.ADMIN, is_active=True).distinct()
        try:
            notify_many(admins, f"Repeated failed sign-ins from {ip}",
                        body=f"{n} failures within {window // 60} minutes, possibly password "
                             "guessing. Review the audit log for auth.login failures.",
                        link="/audit", category="security", level=NotificationLevel.CRITICAL,
                        dedupe_key=f"ipfail:{ip}:{hour}")
        except Exception:
            log.exception("brute-force notification failed")
    return n
