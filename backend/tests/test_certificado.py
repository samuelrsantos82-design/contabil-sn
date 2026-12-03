from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
from cryptography.x509.oid import NameOID

from app.services.certificados import contexto_ssl, info_pfx


def gera_pfx(senha="1234"):
    chave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "EMPRESA TESTE LTDA:11222333000181")])
    agora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nome).issuer_name(nome).public_key(chave.public_key())
            .serial_number(1).not_valid_before(agora).not_valid_after(agora + timedelta(days=365))
            .sign(chave, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(b"t", chave, cert, None, BestAvailableEncryption(senha.encode()))


def test_info_e_contexto():
    pfx = gera_pfx()
    info = info_pfx(pfx, "1234")
    assert info.documento == "11222333000181"
    assert info.titular == "EMPRESA TESTE LTDA"
    assert contexto_ssl(pfx, "1234") is not None


def test_senha_errada():
    import pytest
    with pytest.raises(ValueError):
        info_pfx(gera_pfx(), "errada")
