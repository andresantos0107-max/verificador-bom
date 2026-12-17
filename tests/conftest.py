import shutil
from pathlib import Path

import pytest

from gerar_dados_exemplo import gerar
from verificador_bom.config import carregar_config

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture()
def projeto(tmp_path: Path) -> Path:
    """Cópia isolada do projeto com dados de exemplo recém-gerados."""
    (tmp_path / "config").mkdir()
    shutil.copy(RAIZ / "config" / "parametros.yaml", tmp_path / "config" / "parametros.yaml")
    gerar(tmp_path / "dados" / "exemplo")
    return tmp_path


@pytest.fixture()
def cfg(projeto: Path):
    c = carregar_config(projeto / "config" / "parametros.yaml")
    c.ia.modo = "heuristica"
    return c
