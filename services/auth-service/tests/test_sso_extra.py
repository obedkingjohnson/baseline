"""OIDC URL and SAML signature verification."""

import base64
from xml.etree import ElementTree as ET

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509 import CertificateBuilder, Name, NameAttribute
from cryptography.x509.oid import NameOID
from datetime import datetime, timedelta, timezone

from app.services.sso_extra import oidc_authorize_url, saml_identity, saml_redirect_url


def test_oidc_and_saml_urls():
    url = oidc_authorize_url(
        issuer="https://idp.example", client_id="client", redirect_uri="https://app.example/cb",
        state="state", nonce="nonce", challenge="chal",
    )
    assert url.startswith("https://idp.example/authorize?")
    assert "code_challenge=chal" in url
    redirect = saml_redirect_url(
        idp_url="https://idp.example/sso", entity_id="baseline", acs_url="https://app.example/acs", request_id="_abc",
    )
    assert "SAMLRequest=" in redirect


def test_saml_identity_checks_the_signature():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = Name([NameAttribute(NameOID.COMMON_NAME, "idp.example")])
    cert = (
        CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(datetime.now(timezone.utc) - timedelta(days=1))
        .not_valid_after(datetime.now(timezone.utc) + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    xml = """<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" xmlns:ds="http://www.w3.org/2000/09/xmldsig#">
      <samlp:Status><samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/></samlp:Status>
      <saml:Assertion>
        <saml:Audience>baseline</saml:Audience>
        <saml:NameID>operator@example.com</saml:NameID>
        <ds:Signature><ds:SignedInfo><ds:CanonicalizationMethod Algorithm="http://www.w3.org/2001/10/xml-exc-c14n#"/></ds:SignedInfo><ds:SignatureValue></ds:SignatureValue></ds:Signature>
      </saml:Assertion>
    </samlp:Response>"""
    root = ET.fromstring(xml)
    info = root.find(".//{http://www.w3.org/2000/09/xmldsig#}SignedInfo")
    signature = key.sign(ET.tostring(info), padding.PKCS1v15(), hashes.SHA256())
    root.find(".//{http://www.w3.org/2000/09/xmldsig#}SignatureValue").text = base64.b64encode(signature).decode()
    email = saml_identity(ET.tostring(root), pem, "baseline")
    assert email == "operator@example.com"
    root.find(".//{http://www.w3.org/2000/09/xmldsig#}SignatureValue").text = base64.b64encode(b"nope").decode()
    try:
        saml_identity(ET.tostring(root), pem, "baseline")
    except ValueError:
        pass
    else:
        raise AssertionError("a bad signature was accepted")
