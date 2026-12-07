import pytest

from umbra.core.sanitize import FALLBACK, sanitize_filename


@pytest.mark.req("FR-IMG-07")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("report.pdf", "report.pdf"),
        ("../../etc/passwd", "passwd"),
        ("..\\..\\windows\\system32\\cmd.exe", "cmd.exe"),
        ("/abs/path/file.txt", "file.txt"),
        ("evil\x00name.txt", "evilname.txt"),
        ("invoice‮fdp.exe", "invoicefdp.exe"),  # RTL override stripped
        ("...hidden", "hidden"),
        ("CON.txt", "_CON.txt"),
        ("a:b*c?.txt", "a_b_c_.txt"),
        ("", FALLBACK),
        (None, FALLBACK),
        ("../", FALLBACK),
        ("   ", FALLBACK),
    ],
)
def test_sanitize(raw, expected):
    assert sanitize_filename(raw) == expected


def test_long_names_truncated_keep_extension():
    out = sanitize_filename("a" * 400 + ".pdf")
    assert out.endswith(".pdf")
    assert len(out.encode()) <= 255
