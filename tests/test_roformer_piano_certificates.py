"""roformer_piano's download behind a company's proxy (SPEC.md, module `piano-app`, scope 10):
requests gets the system's certificates beside certifi's, and checking stays on."""

import importlib.util
import ssl
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "roformer_piano_certificates",
    ROOT / "adapters" / "separators" / "roformer_piano" / "certificates.py",
)
assert _spec and _spec.loader
certificates = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(certificates)


class _Context:
    def get_ca_certs(self, binary_form: bool) -> list[bytes]:
        assert binary_form
        return [b"from the store"]


def _store(monkeypatch) -> str:
    """One certificate in the system's store, and how it looks as PEM."""
    monkeypatch.setattr(certificates.ssl, "create_default_context", _Context)
    return ssl.DER_cert_to_PEM_cert(b"from the store")


def test_the_store_and_the_first_bundle_there_are_taken(monkeypatch, tmp_path):
    pem = _store(monkeypatch)
    second, third = tmp_path / "second.crt", tmp_path / "third.crt"
    second.write_text("SECOND", encoding="utf-8")
    third.write_text("THIRD", encoding="utf-8")
    found = certificates.system_certificates([tmp_path / "missing.crt", second, third])
    assert pem in found and "SECOND" in found and "THIRD" not in found


def test_requests_trusts_certifis_list_and_the_systems(monkeypatch, tmp_path):
    pem = _store(monkeypatch)
    known, target = tmp_path / "certifi.pem", tmp_path / "trusted.pem"
    known.write_text("CERTIFI", encoding="utf-8")
    env: dict[str, str] = {}
    certificates.trust_system_certificates(known, target, env)
    assert env == {"REQUESTS_CA_BUNDLE": str(target)}
    written = target.read_text(encoding="utf-8")
    assert written.startswith("CERTIFI\n") and pem in written


def test_a_list_the_user_chose_stays(tmp_path):
    for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        env = {name: "/company.pem"}
        certificates.trust_system_certificates(tmp_path / "none", tmp_path / "trusted.pem", env)
        assert env == {name: "/company.pem"}
        assert not (tmp_path / "trusted.pem").exists()
