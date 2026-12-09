"""Generic OIDC and SAML 2.0 helpers.

OIDC is the authorization-code flow with PKCE. SAML is the POST binding:
the login redirect carries a deflated AuthnRequest, and the assertion
consumer checks the status, the audience, and an RSA-SHA256 signature over
the SignedInfo element using the IdP certificate from the environment.
"""

from __future__ import annotations

import base64
import urllib.parse
import zlib
from xml.etree import ElementTree as ET

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.x509 import load_pem_x509_certificate

SAML_NS = {
    "samlp": "urn:oasis:names:tc:SAML:2.0:protocol",
    "saml": "urn:oasis:names:tc:SAML:2.0:assertion",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}


def oidc_authorize_url(*, issuer: str, client_id: str, redirect_uri: str, state: str,
                       nonce: str, challenge: str) -> str:
    query = urllib.parse.urlencode({
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return issuer.rstrip("/") + "/authorize?" + query


def saml_redirect_url(*, idp_url: str, entity_id: str, acs_url: str, request_id: str) -> str:
    xml = (
        f'<samlp:AuthnRequest xmlns:samlp="{SAML_NS["samlp"]}" ID="{request_id}" Version="2.0" '
        f'IssueInstant="2026-12-09T00:00:00Z" AssertionConsumerServiceURL="{acs_url}">'
        f'<saml:Issuer xmlns:saml="{SAML_NS["saml"]}">{entity_id}</saml:Issuer>'
        f"</samlp:AuthnRequest>"
    )
    encoded = base64.b64encode(zlib.compress(xml.encode())[2:-4]).decode()
    return idp_url + ("&" if "?" in idp_url else "?") + urllib.parse.urlencode({"SAMLRequest": encoded})


def saml_identity(payload: bytes, cert_pem: str, audience: str) -> str:
    """Return the email NameID after the status, audience and signature check."""
    root = ET.fromstring(payload)
    status = root.find(".//samlp:StatusCode", SAML_NS)
    if status is None or not str(status.get("Value", "")).endswith(":Success"):
        raise ValueError("The SAML response was not successful.")
    audiences = [node.text or "" for node in root.findall(".//saml:Audience", SAML_NS)]
    if audience and audience not in audiences:
        raise ValueError("The SAML audience does not match this server.")
    name = root.find(".//saml:NameID", SAML_NS)
    if name is None or not (name.text or "").strip():
        raise ValueError("The SAML response has no email.")
    _verify_signature(root, cert_pem)
    return name.text.strip().lower()


def _verify_signature(root: ET.Element, cert_pem: str) -> None:
    if not cert_pem.strip():
        raise ValueError("SAML_IDP_CERT is not configured.")
    signature = root.find(".//ds:SignatureValue", SAML_NS)
    info = root.find(".//ds:SignedInfo", SAML_NS)
    if signature is None or info is None or not (signature.text or "").strip():
        raise ValueError("The SAML response is not signed.")
    certificate = load_pem_x509_certificate(cert_pem.encode())
    signed = ET.tostring(info, encoding="utf-8")
    try:
        certificate.public_key().verify(
            base64.b64decode("".join(signature.text.split())),
            signed,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )
    except Exception as exc:
        raise ValueError("The SAML signature is not valid.") from exc
