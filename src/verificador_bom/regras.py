"""Regras de verificação de um par pai/componente presente nas duas fontes.

Cada regra é uma função pequena e independente, registrada com @regra.
Para criar uma regra nova: escreva a função, registre com o tipo de
divergência e adicione a entrada correspondente em `regras:` no YAML.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from rapidfuzz import fuzz

from .config import Config
from .modelos import ItemBOM, TipoDivergencia
from .normalizacao import Normalizador


@dataclass
class Achado:
    """Resultado bruto de uma regra (vira Divergencia no comparador)."""

    tipo: TipoDivergencia
    mensagem: str
    valor_desenho: str = ""
    valor_erp: str = ""


Contexto = tuple[Config, Normalizador]
FuncaoRegra = Callable[[ItemBOM, ItemBOM, dict | None, Contexto], Achado | None]

REGISTRO: dict[TipoDivergencia, FuncaoRegra] = {}


def regra(tipo: TipoDivergencia):
    def deco(fn: FuncaoRegra) -> FuncaoRegra:
        REGISTRO[tipo] = fn
        return fn

    return deco


# ----------------------------------------------------------------- helpers
def sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in s if not unicodedata.combining(c)).upper().strip()


def similaridade(a: str, b: str) -> float:
    return fuzz.token_set_ratio(sem_acento(a), sem_acento(b))


def fmt_qtd(q: float | None) -> str:
    if q is None:
        return ""
    return f"{q:,.4f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")


# ------------------------------------------------------------------ regras
@regra(TipoDivergencia.UNIDADE_DIVERGENTE)
def unidade(d: ItemBOM, e: ItemBOM, cad: dict | None, ctx: Contexto) -> Achado | None:
    _, norm = ctx
    if norm.converter(1.0, d.unidade, e.unidade) is None:
        return Achado(
            TipoDivergencia.UNIDADE_DIVERGENTE,
            f"Unidade {d.unidade} no desenho e {e.unidade} no ERP, sem conversão cadastrada: "
            f"não dá para saber se a quantidade está certa.",
            f"{fmt_qtd(d.quantidade)} {d.unidade}", f"{fmt_qtd(e.quantidade)} {e.unidade}",
        )
    return None


@regra(TipoDivergencia.QUANTIDADE_DIVERGENTE)
def quantidade(d: ItemBOM, e: ItemBOM, cad: dict | None, ctx: Contexto) -> Achado | None:
    cfg, norm = ctx
    qd = norm.converter(d.quantidade, d.unidade, e.unidade)
    if qd is None:  # a regra de unidade já acusa
        return None
    r = cfg.regra(TipoDivergencia.QUANTIDADE_DIVERGENTE)
    tol = max(
        float(r.param("tolerancia_absoluta", 0.0)),
        float(r.param("tolerancia_relativa", 0.0)) * max(abs(qd), abs(e.quantidade)),
    )
    if abs(qd - e.quantidade) > tol + 1e-12:
        conv = f" (convertido de {fmt_qtd(d.quantidade)} {d.unidade})" if d.unidade != e.unidade else ""
        delta = (e.quantidade - qd) / qd * 100 if qd else float("inf")
        return Achado(
            TipoDivergencia.QUANTIDADE_DIVERGENTE,
            f"Desenho pede {fmt_qtd(qd)} {e.unidade}{conv}, ERP consome {fmt_qtd(e.quantidade)} "
            f"{e.unidade} ({delta:+.1f}%).",
            f"{fmt_qtd(d.quantidade)} {d.unidade}", f"{fmt_qtd(e.quantidade)} {e.unidade}",
        )
    return None


@regra(TipoDivergencia.REVISAO_DIVERGENTE)
def revisao(d: ItemBOM, e: ItemBOM, cad: dict | None, ctx: Contexto) -> Achado | None:
    rev_erp = (cad or {}).get("revisao") or e.revisao
    if d.revisao and rev_erp and d.revisao != rev_erp:
        return Achado(
            TipoDivergencia.REVISAO_DIVERGENTE,
            f"Desenho referencia a revisão {d.revisao}; ERP está na revisão {rev_erp}.",
            d.revisao, rev_erp,
        )
    return None


@regra(TipoDivergencia.DESCRICAO_DIVERGENTE)
def descricao(d: ItemBOM, e: ItemBOM, cad: dict | None, ctx: Contexto) -> Achado | None:
    cfg, _ = ctx
    desc_erp = (cad or {}).get("descricao") or e.descricao
    if not d.descricao or not desc_erp:
        return None
    minimo = float(cfg.regra(TipoDivergencia.DESCRICAO_DIVERGENTE).param("similaridade_minima", 70))
    sim = similaridade(d.descricao, desc_erp)
    if sim < minimo:
        return Achado(
            TipoDivergencia.DESCRICAO_DIVERGENTE,
            f"Descrições pouco parecidas (similaridade {sim:.0f}%, mínimo {minimo:.0f}%).",
            d.descricao, desc_erp,
        )
    return None


def _material(s: str) -> str:
    return re.sub(r"[\s\-_.]", "", sem_acento(s))


@regra(TipoDivergencia.MATERIAL_DIVERGENTE)
def material(d: ItemBOM, e: ItemBOM, cad: dict | None, ctx: Contexto) -> Achado | None:
    mat_erp = (cad or {}).get("material") or e.material
    if d.material and mat_erp and _material(d.material) != _material(mat_erp):
        return Achado(
            TipoDivergencia.MATERIAL_DIVERGENTE,
            f"Material {d.material} no desenho e {mat_erp} no cadastro do ERP.",
            d.material, mat_erp,
        )
    return None
