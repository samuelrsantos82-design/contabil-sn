"""Leitura de certificados A1 (.pfx/.p12) e criação de conexões mTLS."""
import os
import re
import ssl
import tempfile
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.hazmat.primitives.serialization import (BestAvailableEncryption, Encoding,
                                                          PrivateFormat, pkcs12)
from cryptography.x509.oid import NameOID


@dataclass
class InfoCertificado:
    titular: str
    documento: str
    validade: datetime


def ler_pfx(pfx: bytes, senha: str):
    try:
        chave, cert, extras = pkcs12.load_key_and_certificates(pfx, senha.encode())
    except ValueError as e:
        raise ValueError("Não foi possível abrir o certificado. Confira o arquivo e a senha.") from e
    if cert is None or chave is None:
        raise ValueError("O arquivo não contém certificado e chave privada (precisa ser A1).")
    return chave, cert, extras or []


def info_pfx(pfx: bytes, senha: str) -> InfoCertificado:
    _, cert, _ = ler_pfx(pfx, senha)
    cn = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    nome = cn[0].value if cn else cert.subject.rfc4514_string()
    # e-CNPJ ICP-Brasil: "RAZAO SOCIAL:12345678000199"
    doc = ""
    m = re.search(r":(\d{14}|\d{11})$", nome)
    if m:
        doc = m.group(1)
        nome = nome[: m.start()]
    else:
        try:
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            for other in san.get_values_for_type(x509.OtherName):
                # 2.16.76.1.3.3 = CNPJ (ICP-Brasil)
                if other.type_id.dotted_string == "2.16.76.1.3.3":
                    digits = re.sub(r"\D", "", other.value.decode("latin-1", "ignore"))
                    doc = digits[-14:]
        except x509.ExtensionNotFound:
            pass
    return InfoCertificado(titular=nome.strip(), documento=doc, validade=cert.not_valid_after_utc)


def contexto_ssl(pfx: bytes, senha: str, tls12: bool = False) -> ssl.SSLContext:
    """Cria um SSLContext com o certificado do cliente para autenticação mTLS.

    - post_handshake_auth: servidores do governo (ADN) pedem o certificado do
      cliente depois do handshake no TLS 1.3. Sem isso, o servidor derruba a
      conexão ("Server disconnected without sending a response").
    - tls12=True: modo de compatibilidade, limita ao TLS 1.2 (renegociação).

    O ssl do Python só carrega certificado a partir de arquivo, então gravamos um
    PEM temporário (com a chave cifrada) e o apagamos imediatamente.
    """
    chave, cert, extras = ler_pfx(pfx, senha)
    senha_tmp = os.urandom(16).hex().encode()
    pem = chave.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(senha_tmp))
    pem += cert.public_bytes(Encoding.PEM)
    for c in extras:
        pem += c.public_bytes(Encoding.PEM)
    ctx = ssl.create_default_context()
    ctx.post_handshake_auth = True
    if tls12:
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0)
    fd, caminho = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        ctx.load_cert_chain(caminho, password=senha_tmp)
    finally:
        os.remove(caminho)
    return ctx


def pem_chave_e_cert(pfx: bytes, senha: str) -> tuple[bytes, bytes]:
    """Chave privada (sem senha, só em memória) e certificado em PEM, para assinar XML."""
    from cryptography.hazmat.primitives.serialization import NoEncryption
    chave, cert, _ = ler_pfx(pfx, senha)
    return (chave.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()), cert.public_bytes(Encoding.PEM))
