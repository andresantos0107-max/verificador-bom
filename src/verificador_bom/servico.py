"""Ponto de entrada único usado pela CLI, pelo painel e pelos testes."""

from __future__ import annotations

from .comparador import Verificador
from .config import Config
from .ia import analisar
from .modelos import ResultadoVerificacao


def executar(cfg: Config, produtos: list[str] | None = None, usar_ia: bool = True) -> list[ResultadoVerificacao]:
    v = Verificador(cfg)
    alvos = produtos or v.produtos()
    resultados = []
    for p in alvos:
        r = v.verificar(p)
        if usar_ia:
            r.analise = analisar(r, cfg.ia)
        else:
            from .ia import analisar_heuristica
            r.analise = analisar_heuristica(r)
        resultados.append(r)
    return resultados
