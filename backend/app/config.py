"""Configuração do sistema.

Os dados (banco SQLite, chaves de criptografia) ficam numa pasta própria do
usuário, fora da pasta de instalação, para que atualizações não apaguem nada:
- Windows: %APPDATA%\\ContabilSN
- Outros: ~/.contabilsn
Pode ser trocada pela variável de ambiente CONTABIL_DATA_DIR.
Na nuvem basta definir CONTABIL_DATABASE_URL (PostgreSQL).
"""
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "ContabilSN"
    return Path.home() / ".contabilsn"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CONTABIL_", env_file=".env", extra="ignore")

    data_dir: Path = _default_data_dir()
    database_url: str | None = None
    host: str = "127.0.0.1"
    port: int = 8765
    # URL da API de releases do GitHub usada para verificar atualizações
    update_url: str = ""
    # Ambiente das APIs do governo: "producao" ou "homologacao"
    ambiente: str = "producao"
    cookie_secure: bool = False
    # Tela de login. Desligada por enquanto (o sistema abre direto como o
    # administrador). Para religar: variável de ambiente CONTABIL_LOGIN=true.
    login: bool = False
    token_horas: int = 12
    # v0.19.0: agendador da Apuração automática (confere as rotinas a cada minuto)
    agendador: bool = True

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'contabil.db').as_posix()}"

    def _read_or_create(self, name: str, factory) -> bytes:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path = self.data_dir / name
        if not path.exists():
            path.write_bytes(factory())
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        return path.read_bytes()

    @property
    def jwt_secret(self) -> str:
        env = os.environ.get("CONTABIL_JWT_SECRET")
        if env:
            return env
        return self._read_or_create("jwt.key", lambda: secrets.token_hex(32).encode()).decode()

    @property
    def fernet_key(self) -> bytes:
        env = os.environ.get("CONTABIL_FERNET_KEY")
        if env:
            return env.encode()
        from cryptography.fernet import Fernet

        return self._read_or_create("cripto.key", Fernet.generate_key)


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
