"""Leitura e validação do arquivo de parametrização (YAML).

Usa Pydantic para que um erro de digitação no YAML vire uma mensagem clara
logo na inicialização, e não um KeyError no meio da verificação.
"""

from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .modelos import Severidade, TipoDivergencia


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ColunasDesenho(_Base):
    codigo: str
    quantidade: str
    item: str | None = None
    pai: str | None = None
    descricao: str | None = None
    unidade: str | None = None
    material: str | None = None
    revisao: str | None = None


class ConfigDesenho(_Base):
    pasta: str
    colunas: ColunasDesenho
    separador_csv: str = ";"
    decimal_csv: str = ","
    encoding: str = "utf-8"
    arquivo_revisoes: str | None = None


class ConfigERP(_Base):
    conexao: str
    consulta_estrutura: str
    consulta_produtos: str

    @field_validator("conexao")
    @classmethod
    def _expandir_variaveis(cls, v: str) -> str:
        """Troca ${VAR} pelo valor da variável de ambiente."""

        def troca(m: re.Match) -> str:
            nome = m.group(1)
            if nome not in os.environ:
                raise ValueError(f"variável de ambiente {nome} não definida")
            return os.environ[nome]

        return re.sub(r"\$\{(\w+)\}", troca, v)


class NormalizacaoCodigo(_Base):
    maiusculas: bool = True
    remover_espacos: bool = True
    remover_caracteres: str = ""
    remover_zeros_esquerda: bool = False


class ConversaoUnidade(_Base):
    de: str
    para: str
    fator: float


class ConfigNormalizacao(_Base):
    codigo: NormalizacaoCodigo = NormalizacaoCodigo()
    arquivo_de_para: str | None = None
    unidades_sinonimos: dict[str, list[str]] = Field(default_factory=dict)
    conversoes_unidade: list[ConversaoUnidade] = Field(default_factory=list)


class ConfigComparacao(_Base):
    modo: Literal["por_nivel", "explodido"] = "por_nivel"
    data_referencia: date | None = None
    ignorar_tipos_erp: list[str] = Field(default_factory=list)
    ignorar_codigos: list[str] = Field(default_factory=list)
    limitar_profundidade_ao_desenho: bool = True

    @property
    def data_ref(self) -> date:
        return self.data_referencia or date.today()


class Regra(BaseModel):
    """Parâmetros de uma regra. Campos extras (tolerâncias) são livres."""

    model_config = ConfigDict(extra="allow")

    ativa: bool = True
    severidade: Severidade = Severidade.MEDIA

    def param(self, nome: str, padrao=None):
        return (self.model_extra or {}).get(nome, padrao)


class ConfigIA(_Base):
    modo: Literal["auto", "claude", "heuristica"] = "auto"
    modelo: str = "claude-opus-5-5"
    esforco: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    max_divergencias_enviadas: int = 200


class ConfigSaida(_Base):
    pasta: str = "relatorios"
    formatos: list[Literal["html", "xlsx", "json"]] = ["html", "xlsx", "json"]


class Config(_Base):
    empresa: str = ""
    desenho: ConfigDesenho
    erp: ConfigERP
    normalizacao: ConfigNormalizacao = ConfigNormalizacao()
    comparacao: ConfigComparacao = ConfigComparacao()
    regras: dict[TipoDivergencia, Regra] = Field(default_factory=dict)
    ia: ConfigIA = ConfigIA()
    saida: ConfigSaida = ConfigSaida()

    # Diretório base para resolver caminhos relativos do YAML
    base_dir: Path = Path(".")

    def regra(self, tipo: TipoDivergencia) -> Regra:
        return self.regras.get(tipo, Regra())

    def caminho(self, relativo: str | None) -> Path | None:
        if not relativo:
            return None
        p = Path(relativo)
        return p if p.is_absolute() else (self.base_dir / p)


def carregar_config(caminho: str | Path) -> Config:
    caminho = Path(caminho).resolve()
    with open(caminho, encoding="utf-8") as f:
        dados = yaml.safe_load(f) or {}
    # caminhos relativos do YAML são relativos à raiz do projeto
    # (pasta pai de config/), ou à pasta do próprio YAML.
    base = caminho.parent.parent if caminho.parent.name == "config" else caminho.parent
    dados["base_dir"] = base
    return Config.model_validate(dados)
