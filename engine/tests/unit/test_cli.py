import json

from tests.conftest import encode, natural_like
from umbra.cli import main


def test_cli_embed_extract_text(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(40, 40)))
    out = tmp_path / "stego.png"
    assert main(["embed", str(cover), str(out), "--text", "cli secret"]) == 0
    capsys.readouterr()
    assert main(["extract", str(out)]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["text"] == "cli secret"
    assert info["integrity_verified"] is True


def test_cli_file_roundtrip_and_sanitised_output(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(64, 64)))
    payload = tmp_path / "notes.txt"
    payload.write_bytes(b"file payload")
    out = tmp_path / "stego.png"
    assert main(["embed", str(cover), str(out), "--file", str(payload)]) == 0
    capsys.readouterr()
    rec = tmp_path / "rec"
    assert main(["extract", str(out), "--out-dir", str(rec)]) == 0
    info = json.loads(capsys.readouterr().out)
    assert (rec / "notes.txt").read_bytes() == b"file payload"
    assert info["filename"] == "notes.txt"


def test_cli_refuses_overwriting_cover(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(40, 40)))
    before = cover.read_bytes()
    assert main(["embed", str(cover), str(cover), "--text", "x"]) == 2
    assert cover.read_bytes() == before


def test_cli_error_codes(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(40, 40)))
    assert main(["extract", str(cover)]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "NO_PAYLOAD_FOUND"


def test_cli_capacity_and_algorithms(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(40, 40)))
    assert main(["capacity", str(cover), "--payload-bytes", "100"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["fits"] is True and rep["carrier_bytes"] == 600
    assert main(["algorithms"]) == 0
    assert "image.lsb.sequential.v1" in capsys.readouterr().out


def test_cli_encrypted_password_from_stdin(tmp_path, capsys, monkeypatch):
    import io

    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(64, 64)))
    out = tmp_path / "stego.png"
    monkeypatch.setattr("sys.stdin", io.StringIO("s3cret pass\n"))
    assert main(["embed", str(cover), str(out), "--text", "enc", "--password-stdin",
                 "--profile", "stealth"]) == 0
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin", io.StringIO("s3cret pass\n"))
    assert main(["extract", str(out), "--password-stdin"]) == 0
    assert json.loads(capsys.readouterr().out)["text"] == "enc"
    monkeypatch.setattr("sys.stdin", io.StringIO("wrong\n"))
    assert main(["extract", str(out), "--password-stdin"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "NO_PAYLOAD_OR_WRONG_PASSWORD"


def test_cli_compare(tmp_path, capsys):
    cover = tmp_path / "cover.png"
    cover.write_bytes(encode(natural_like(64, 64)))
    assert main(["compare", str(cover), "--text", "cmp", "--no-ssim",
                 "--algorithm", "image.lsb.sequential.v1", "--algorithm", "image.dct.qim.v1"]) == 0
    runs = json.loads(capsys.readouterr().out)
    assert [r["algorithm"] for r in runs] == ["image.lsb.sequential.v1", "image.dct.qim.v1"]
    assert all(r["status"] == "ok" and r["roundtrip_verified"] for r in runs)


def test_cli_audio_embed_extract(tmp_path, capsys):
    from tests.unit.test_audio import tone
    from umbra.audio.io import save_wav

    cover = tmp_path / "cover.wav"
    cover.write_bytes(save_wav(tone()))
    out = tmp_path / "stego.wav"
    assert main(["embed", str(cover), str(out), "--text", "wav secret"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["algorithm"] == "audio.wav.lsb.v1" and out.read_bytes()[:4] == b"RIFF"
    assert main(["extract", str(out)]) == 0
    assert json.loads(capsys.readouterr().out)["text"] == "wav secret"
    assert main(["capacity", str(cover)]) == 0
    assert json.loads(capsys.readouterr().out)["media"] == "audio"


def test_cli_analyze(tmp_path, capsys):
    cover = tmp_path / "c.png"
    cover.write_bytes(encode(natural_like(48, 48)))
    stego = tmp_path / "s.png"
    assert main(["embed", str(cover), str(stego), "--text", "x" * 200]) == 0
    capsys.readouterr()
    assert main(["analyze", str(stego)]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["verdict"] == "STRONG" and rep["signature"]["format"] == "Umbra marked container"
    assert "histogram" not in rep["overall"]


def test_cli_classify(tmp_path, capsys):
    cover = tmp_path / "c.png"
    cover.write_bytes(encode(natural_like(48, 48)))
    assert main(["classify", str(cover)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert 0 <= out["probability"] <= 1 and out["model_id"] == "umbra-steg-hgb-v1"


def test_cli_embed_with_ecc_and_robustness(tmp_path, capsys):
    cover = tmp_path / "c.png"
    cover.write_bytes(encode(natural_like(128, 128)))
    stego = tmp_path / "s.png"
    assert main(["embed", str(cover), str(stego), "--text", "hi", "--ecc", "low"]) == 0
    assert json.loads(capsys.readouterr().out)["ecc_nsym"] == 16
    assert main(["extract", str(stego)]) == 0
    capsys.readouterr()
    assert main(["robustness", str(cover), "--payload-bytes", "32", "--algorithm",
                 "image.lsb.sequential.v1", "--attack", "none", "--attack", "jpeg90"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert [c["recovered"] for c in rep["rows"][0]["cells"]] == [True, False]
