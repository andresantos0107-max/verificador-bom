"""Normalização de códigos e unidades de medida.

É aqui que se resolve a maior parte dos "falsos positivos" de um verificador
de BOM: o PDM grava "CH-1020.3" e o ERP grava "CH10203"; o projetista escreve
"PÇ" e o cadastro usa "PC"; o desenho cota um tubo em mm e o ERP consome em m.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .config import Config


class Normalizador:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        n = cfg.normalizacao
        self._re_remover = re.compile(n.codigo.remover_caracteres) if n.codigo.remover_caracteres else None
        self._de_para = self._carregar_de_para(cfg.caminho(n.arquivo_de_para))
        self._sinonimos: dict[str, str] = {}
        for padrao, lista in n.unidades_sinonimos.items():
            self._sinonimos[padrao.upper()] = padrao.upper()
            for s in lista:
                self._sinonimos[s.upper()] = padrao.upper()
        self._conversoes = {(c.de.upper(), c.para.upper()): c.fator for c in n.conversoes_unidade}
        self._ignorar = [re.compile(p) for p in cfg.comparacao.ignorar_codigos]

    # ------------------------------------------------------------------ código
    def _limpar(self, codigo: str) -> str:
        c = str(codigo or "").strip()
        o = self.cfg.normalizacao.codigo
        if o.maiusculas:
            c = c.upper()
        if o.remover_espacos:
            c = re.sub(r"\s+", "", c)
        if self._re_remover:
            c = self._re_remover.sub("", c)
        if o.remover_zeros_esquerda:
            c = c.lstrip("0") or "0"
        return c

    def codigo(self, codigo: str, aplicar_de_para: bool = False) -> str:
        c = self._limpar(codigo)
        if aplicar_de_para:
            c = self._de_para.get(c, c)
        return c

    def ignorado(self, codigo_normalizado: str) -> bool:
        return any(r.search(codigo_normalizado) for r in self._ignorar)

    def _carregar_de_para(self, caminho: Path | None) -> dict[str, str]:
        if not caminho or not caminho.exists():
            return {}
        mapa: dict[str, str] = {}
        with open(caminho, encoding="utf-8") as f:
            for linha in csv.DictReader(f, delimiter=";"):
                mapa[self._limpar(linha["codigo_desenho"])] = self._limpar(linha["codigo_erp"])
        return mapa

    # ----------------------------------------------------------------- unidade
    def unidade(self, un: str) -> str:
        u = str(un or "").strip().upper()
        return self._sinonimos.get(u, u)

    def converter(self, qtd: float, de: str, para: str) -> float | None:
        """Converte qtd da unidade `de` para `para`. None se não houver regra."""
        de, para = self.unidade(de), self.unidade(para)
        if de == para:
            return qtd
        if (de, para) in self._conversoes:
            return qtd * self._conversoes[(de, para)]
        if (para, de) in self._conversoes:
            return qtd / self._conversoes[(para, de)]
        return None

    # --------------------------------------------------------------- revisão
    @staticmethod
    def revisao(rev: str) -> str:
        r = str(rev or "").strip().upper()
        r = re.sub(r"^(REV\.?|R)\s*", "", r)
        return r.lstrip("0") or ("0" if r else "")
