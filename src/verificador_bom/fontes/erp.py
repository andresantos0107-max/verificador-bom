"""Leitura da estrutura de produto cadastrada no ERP (banco SQL).

A consulta vem do YAML, então o mesmo código atende Protheus (SG1/SB1),
Senior, Datasul, SAP (via réplica) ou um banco próprio: basta a consulta
devolver as colunas com os aliases padronizados.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime

import pandas as pd

from ..config import Config
from ..modelos import ItemBOM, Origem
from ..normalizacao import Normalizador

COLUNAS_OBRIGATORIAS = {"pai", "filho", "quantidade", "unidade"}


class FonteERP:
    def __init__(self, cfg: Config, norm: Normalizador):
        self.cfg = cfg
        self.norm = norm
        self.data_ref = cfg.comparacao.data_ref
        with self._conexao() as con:
            estrutura = pd.read_sql(cfg.erp.consulta_estrutura, con)
            produtos = pd.read_sql(cfg.erp.consulta_produtos, con)

        faltando = COLUNAS_OBRIGATORIAS - set(estrutura.columns)
        if faltando:
            raise ValueError(f"consulta_estrutura não devolveu as colunas: {sorted(faltando)}")

        self.cadastro: dict[str, dict] = {}
        for r in produtos.fillna("").to_dict("records"):
            cod = self.norm.codigo(r["codigo"])
            r["revisao"] = self.norm.revisao(r.get("revisao", ""))
            r["unidade"] = self.norm.unidade(r.get("unidade", ""))
            self.cadastro[cod] = r

        self._filhos: dict[str, list[ItemBOM]] = {}
        for r in estrutura.fillna("").to_dict("records"):
            item = ItemBOM(
                pai=self.norm.codigo(r["pai"]),
                codigo=self.norm.codigo(r["filho"]),
                codigo_original=str(r["filho"]).strip(),
                quantidade=float(r["quantidade"] or 0),
                unidade=self.norm.unidade(r["unidade"]),
                descricao=str(r.get("descricao", "")).strip(),
                revisao=self.norm.revisao(r.get("revisao", "")),
                material=str(r.get("material", "")).strip(),
                tipo=str(r.get("tipo", "")).strip().upper(),
                sequencia=str(r.get("sequencia", "")).strip(),
                vigente=_vigente(r.get("inicio"), r.get("fim"), self.data_ref),
                origem=Origem.ERP,
            )
            self._filhos.setdefault(item.pai, []).append(item)

    # ------------------------------------------------------------------ API
    def produto(self, codigo: str) -> dict | None:
        return self.cadastro.get(self.norm.codigo(codigo))

    def tem_estrutura(self, codigo: str) -> bool:
        return self.norm.codigo(codigo) in self._filhos

    def carregar(self, produto: str, incluir_fora_vigencia: bool = True) -> list[ItemBOM]:
        """Explode a estrutura multinível do produto a partir do cadastro.

        Só desce por componentes vigentes; os fora de vigência do nível são
        devolvidos com vigente=False para a regra específica avaliar.
        """
        saida: list[ItemBOM] = []
        self._explodir(self.norm.codigo(produto), 1, set(), saida, incluir_fora_vigencia)
        return saida

    def _explodir(self, pai: str, nivel: int, visitados: set[str], saida: list[ItemBOM], fora: bool):
        if pai in visitados:
            return
        visitados = visitados | {pai}
        for it in self._filhos.get(pai, []):
            if not it.vigente and not fora:
                continue
            copia = ItemBOM(**{**it.__dict__, "nivel": nivel})
            saida.append(copia)
            if it.vigente:
                self._explodir(it.codigo, nivel + 1, visitados, saida, fora)

    # ------------------------------------------------------------ conexão
    @contextmanager
    def _conexao(self):
        url = self.cfg.erp.conexao
        if url.startswith("sqlite:///"):
            caminho = self.cfg.caminho(url.removeprefix("sqlite:///"))
            if not caminho.exists():
                raise FileNotFoundError(f"Banco SQLite não encontrado: {caminho}")
            con = sqlite3.connect(caminho)
            try:
                yield con
            finally:
                con.close()
        else:
            try:
                from sqlalchemy import create_engine
            except ImportError as e:  # pragma: no cover
                raise ImportError("Para bancos além de SQLite instale: pip install '.[sql]'") from e
            engine = create_engine(url)
            with engine.connect() as con:
                yield con


def _data(v) -> date | None:
    if v is None or v == "" or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%Y%m%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _vigente(inicio, fim, ref: date) -> bool:
    ini, f = _data(inicio), _data(fim)
    if ini and ini > ref:
        return False
    return not (f and f < ref)
