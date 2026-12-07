"""The certificates setup.py's download trusts (SPEC.md, module `piano-app`, scope 10).
audio-separator downloads with requests, which trusts only certifi's list: behind a company's
proxy that inspects TLS, whose certificate only the system knows, the download fails. Only the
standard library, so the harness's tests can load it."""

import os
import ssl
from collections.abc import Iterable, MutableMapping
from pathlib import Path

# Where Linux and macOS keep the trusted certificates as one file. uv's Python may look at
# another path than the distribution's, and a folder of certificates is not listed by `ssl`.
SYSTEM_BUNDLES = (
    Path("/etc/ssl/certs/ca-certificates.crt"),  # Debian, Ubuntu, Arch, the Flatpak runtime
    Path("/etc/pki/tls/certs/ca-bundle.crt"),  # Fedora
    Path("/etc/ssl/cert.pem"),  # macOS, Alpine
)


def system_certificates(bundles: Iterable[Path] = SYSTEM_BUNDLES) -> str:
    """The system's trusted certificates as PEM: what Python loads by default (on Windows the
    certificate store) and the first of `bundles` that exists."""
    loaded = ssl.create_default_context().get_ca_certs(binary_form=True)
    found = [ssl.DER_cert_to_PEM_cert(certificate) for certificate in loaded]
    found += [b.read_text(encoding="utf-8", errors="replace") for b in bundles if b.is_file()][:1]
    return "\n".join(found)


def trust_system_certificates(
    known: Path, target: Path, env: MutableMapping[str, str] = os.environ
) -> None:
    """Writes `known` (certifi's list) and the system's certificates to `target` and has requests
    use it. The server's chain and name are checked as before. A list the user has chosen
    (REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE) stays."""
    if env.get("REQUESTS_CA_BUNDLE") or env.get("CURL_CA_BUNDLE"):
        return
    own = known.read_text(encoding="utf-8")
    target.write_text(f"{own}\n{system_certificates()}\n", encoding="utf-8")
    env["REQUESTS_CA_BUNDLE"] = str(target)
