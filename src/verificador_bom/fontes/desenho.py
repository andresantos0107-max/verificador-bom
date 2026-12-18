"""Leitura da BOM do desenho (lista de materiais exportada do CAD/PDM).

Layout esperado: um arquivo por conjunto (CSV ou XLSX) em `desenho.pasta`,
com o nome do arquivo igual ao código do conjunto. As colunas são mapeadas
pelo YAML, então o mesmo código lê exports de SolidWorks, Inventor etc.

A hierarquia vem de uma de duas formas:
  * coluna `item` com numeração indentada (1, 1.1, 1.1.2): o pai de "1.1.2"
    é o componente da linha "1.1";
  * coluna `pai` explícita.
Se um componente tiver o próprio arquivo na pasta (subconjunto desenhado à
parte), ele é expandido recursivamente.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pandas as pd

from ..config import Config
from ..modelos import ItemBOM, Origem
from ..normalizacao import Normalizador

EXTENSOES = (".csv", ".xlsx", ".xls")


class FonteDesenho:
    def __init__(self, cfg: Config, norm: Normalizador):
        self.cfg = cfg
        self.norm = norm
        self.pasta = cfg.caminho(cfg.desenho.pasta)
        if not self.pasta or not self.pasta.exists():
            raise FileNotFoundError(f"Pasta de desenhos não encontrada: {self.pasta}")
        self._arquivos = {
            self.norm.codigo(p.stem): p
            for p in sorted(self.pasta.iterdir())
            if p.suffix.lower() in EXTENSOES and not p.stem.startswith("_")
        }
        self._revisoes = self._carregar_revisoes()

    # ------------------------------------------------------------------ API
    def conjuntos(self) -> list[str]:
        return list(self._arquivos)

    def nome_original(self, codigo: str) -> str:
        """Código do conjunto como escrito no nome do arquivo (ex.: CJ-1000)."""
        arq = self._arquivos.get(self.norm.codigo(codigo))
        return arq.stem if arq else codigo

    def existe(self, codigo: str) -> bool:
        return self.norm.codigo(codigo) in self._arquivos

    def revisao(self, conjunto: str) -> str:
        return self._revisoes.get(self.norm.codigo(conjunto), "")

    def carregar(self, conjunto: str) -> list[ItemBOM]:
        """BOM completa (multinível) do conjunto, já normalizada."""
        return self._carregar(self.norm.codigo(conjunto), nivel_base=0, visitados=set())

    # ------------------------------------------------------------- internos
    def _carregar(self, conjunto: str, nivel_base: int, visitados: set[str]) -> list[ItemBOM]:
        if conjunto in visitados:  # proteção contra referência circular
            return []
        visitados = visitados | {conjunto}
        df = self._ler_arquivo(self._arquivos[conjunto])
        col = self.cfg.desenho.colunas
        itens: list[ItemBOM] = []
        codigo_por_item: dict[str, str] = {}

        for _, linha in df.iterrows():
            bruto = str(linha.get(col.codigo, "") or "").strip()
            if not bruto:
                continue
            codigo = self.norm.codigo(bruto, aplicar_de_para=True)
            num_item = str(linha.get(col.item, "") or "").strip() if col.item else ""
            if num_item:
                codigo_por_item[num_item] = codigo

            if col.pai and str(linha.get(col.pai, "") or "").strip():
                pai = self.norm.codigo(linha[col.pai], aplicar_de_para=True)
                nivel = nivel_base + 1
            elif "." in num_item:
                pai_item = num_item.rsplit(".", 1)[0]
                pai = codigo_por_item.get(pai_item, conjunto)
                nivel = nivel_base + num_item.count(".") + 1
            else:
                pai = conjunto
                nivel = nivel_base + 1

            itens.append(
                ItemBOM(
                    pai=pai,
                    codigo=codigo,
                    codigo_original=bruto,
                    quantidade=_num(linha.get(col.quantidade)),
                    unidade=self.norm.unidade(linha.get(col.unidade, "") if col.unidade else "PC") or "PC",
                    descricao=_txt(linha.get(col.descricao)) if col.descricao else "",
                    revisao=self.norm.revisao(linha.get(col.revisao)) if col.revisao else "",
                    material=_txt(linha.get(col.material)) if col.material else "",
                    sequencia=num_item,
                    nivel=nivel,
                    origem=Origem.DESENHO,
                )
            )

        # Subconjuntos com arquivo próprio: expande se ainda não detalhados aqui
        pais_detalhados = {i.pai for i in itens}
        for it in list(itens):
            if it.codigo in self._arquivos and it.codigo not in pais_detalhados and it.codigo != conjunto:
                itens.extend(self._carregar(it.codigo, it.nivel, visitados))
        return itens

    def _ler_arquivo(self, caminho: Path) -> pd.DataFrame:
        d = self.cfg.desenho
        if caminho.suffix.lower() == ".csv":
            return pd.read_csv(
                caminho, sep=d.separador_csv, decimal=d.decimal_csv,
                encoding=d.encoding, dtype=str, keep_default_na=False,
            )
        return pd.read_excel(caminho, dtype=str).fillna("")

    def _carregar_revisoes(self) -> dict[str, str]:
        caminho = self.cfg.caminho(self.cfg.desenho.arquivo_revisoes)
        if not caminho or not caminho.exists():
            return {}
        with open(caminho, encoding="utf-8") as f:
            return {
                self.norm.codigo(l["codigo"]): self.norm.revisao(l["revisao"])
                for l in csv.DictReader(f, delimiter=";")
            }


def _num(v) -> float:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return 0.0
    s = str(v).strip().replace(" ", "")
    if not s:
        return 0.0
    if "," in s and "." in s:  # 1.234,5
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _txt(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()
