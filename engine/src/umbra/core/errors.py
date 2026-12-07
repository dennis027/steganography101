"""Typed engine errors with stable machine-readable codes.

Messages are static or built only from numeric values: user-provided content is
never interpolated, so errors cannot leak payload data.
"""

from __future__ import annotations

from typing import Any


class UmbraError(Exception):
    code = "UMBRA_ERROR"
    default_message = "Engine error"

    def __init__(self, message: str | None = None, **details: Any) -> None:
        super().__init__(message or self.default_message)
        self.message = message or self.default_message
        self.details = details

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class UnsupportedMedia(UmbraError):
    code = "UNSUPPORTED_MEDIA"
    default_message = "The file is not a supported media type"


class ResourceLimitExceeded(UmbraError):
    code = "LIMIT_EXCEEDED"
    default_message = "A safety limit was exceeded"


class CapacityExceeded(UmbraError):
    code = "CAPACITY_EXCEEDED"
    default_message = "Payload exceeds cover capacity"


class NoPayloadFound(UmbraError):
    code = "NO_PAYLOAD_FOUND"
    default_message = "No embedded payload was found"


class HeaderCorrupt(UmbraError):
    code = "HEADER_CORRUPT"
    default_message = "The payload header is corrupted"


class UnsupportedVersion(UmbraError):
    code = "UNSUPPORTED_VERSION"
    default_message = "The payload format version is not supported"


class PayloadCorrupt(UmbraError):
    code = "PAYLOAD_CORRUPT"
    default_message = "The embedded payload is corrupted"


class PasswordRequired(UmbraError):
    code = "PASSWORD_REQUIRED"
    default_message = "The payload is encrypted; a password is required"


class AuthenticationFailed(UmbraError):
    code = "AUTHENTICATION_FAILED"
    default_message = "Decryption failed: wrong password or tampered payload"


class NoPayloadOrWrongPassword(UmbraError):
    code = "NO_PAYLOAD_OR_WRONG_PASSWORD"
    default_message = "No payload found, or the password is wrong"


class IntegrityMismatch(UmbraError):
    code = "INTEGRITY_MISMATCH"
    default_message = "Recovered data does not match its stored SHA-256 hash"


class InvalidParameter(UmbraError):
    code = "INVALID_PARAMETER"
    default_message = "Invalid parameter"


class AlgorithmMismatch(UmbraError):
    code = "ALGORITHM_MISMATCH"
    default_message = "The payload was embedded with a different algorithm"


class EmbeddingFailed(UmbraError):
    code = "EMBEDDING_FAILED"
    default_message = "The cover could not hold the payload stably; try another algorithm"
