"""A camada Claude é testada com um cliente falso: nenhum teste chama a API."""

import json
from types import SimpleNamespace

import anthropic

from verificador_bom.comparador import Verificador
from verificador_bom.ia import analisar


class _Falso:
    def __init__(self, payload):
        self.payload = payload
        self.chamadas = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.chamadas.append(kw)
        return SimpleNamespace(
            stop_reason="end_turn", model=kw["model"],
            content=[SimpleNamespace(type="text", text=json.dumps(self.payload))],
        )


def test_claude_enriquece_divergencias(cfg, monkeypatch):
    res = Verificador(cfg).verificar("CJ2000")
    payload = {
        "resumo_executivo": "Resumo do Claude.",
        "prioridades": ["Corrigir a coroa"],
        "padroes_identificados": ["Divergências concentradas no eixo de saída"],
        "analises": [{"id": "D001", "causa_provavel": "Causa X", "acao_recomendada": "Ação Y", "confianca": "alta"}],
    }
    falso = _Falso(payload)
    monkeypatch.setattr(anthropic, "Anthropic", lambda: falso)
    cfg.ia.modo = "claude"

    analise = analisar(res, cfg.ia)

    assert analise.modo == "claude"
    assert analise.resumo_executivo == "Resumo do Claude."
    d1 = next(d for d in res.divergencias if d.id == "D001")
    assert (d1.causa_provavel, d1.confianca) == ("Causa X", "alta")
    # as demais mantêm a sugestão heurística
    assert all(d.acao_recomendada for d in res.divergencias)
    req = falso.chamadas[0]
    assert req["output_config"]["format"]["type"] == "json_schema"
    assert "EG-2102" in req["messages"][0]["content"]


def test_modo_auto_cai_para_heuristica(cfg, monkeypatch):
    res = Verificador(cfg).verificar("CJ1000")

    def sem_credencial():
        raise TypeError("Could not resolve authentication method")

    monkeypatch.setattr(anthropic, "Anthropic", sem_credencial)
    cfg.ia.modo = "auto"
    analise = analisar(res, cfg.ia)
    assert analise.modo == "heuristica"
    assert "credencial" in analise.observacoes[-1]
