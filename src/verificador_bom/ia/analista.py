"""Camada de IA: o Claude analisa as divergências como um analista de PCP.

O motor de regras encontra *o que* está diferente. O Claude olha o conjunto
das divergências e explica *por que* provavelmente aconteceu, o que fazer
primeiro e quais padrões se repetem (ex.: "todas as divergências estão no
subconjunto X, que mudou de revisão" => provável ECN não implementada).

A resposta vem em JSON validado por schema (structured outputs), então o
relatório nunca depende de interpretar texto livre.
"""

from __future__ import annotations

import json
import logging

from ..config import ConfigIA
from ..modelos import AnaliseIA, ResultadoVerificacao
from .heuristica import analisar_heuristica

log = logging.getLogger(__name__)

PROMPT_SISTEMA = """Você é um analista sênior de PCP e Engenharia de Produto em uma indústria \
metalmecânica brasileira. Recebe o resultado de uma verificação automática que compara a \
lista de materiais do desenho (CAD/PDM) com a estrutura de produto cadastrada no ERP.

Seu trabalho:
1. Para cada divergência, indicar a causa mais provável e a ação concreta (quem faz o quê), \
considerando o contexto do produto inteiro, não só a linha isolada. Use a sugestão \
heurística recebida como ponto de partida e melhore-a quando o contexto permitir.
2. Identificar padrões entre divergências (mesmo subconjunto, mesma revisão, troca \
sistemática de bitola, unidade cadastrada errada em uma família de itens).
3. Escrever um resumo executivo curto (até 4 frases) para o coordenador de PCP decidir \
se libera a ordem de produção.
4. Listar até 5 prioridades, da mais urgente para a menos urgente.

Seja objetivo e use português do Brasil. Não invente códigos nem dados que não estejam \
na entrada. Se a evidência for fraca, diga isso e use confiança "baixa"."""

SCHEMA = {
    "type": "object",
    "properties": {
        "resumo_executivo": {"type": "string"},
        "prioridades": {"type": "array", "items": {"type": "string"}},
        "padroes_identificados": {"type": "array", "items": {"type": "string"}},
        "analises": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "causa_provavel": {"type": "string"},
                    "acao_recomendada": {"type": "string"},
                    "confianca": {"type": "string", "enum": ["alta", "media", "baixa"]},
                },
                "required": ["id", "causa_provavel", "acao_recomendada", "confianca"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["resumo_executivo", "prioridades", "padroes_identificados", "analises"],
    "additionalProperties": False,
}


def _montar_entrada(res: ResultadoVerificacao, limite: int) -> str:
    divs = res.divergencias[:limite]
    entrada = {
        "produto": res.produto_exibicao,
        "descricao": res.descricao_produto,
        "revisao_desenho": res.revisao_desenho,
        "revisao_erp": res.revisao_erp,
        "pares_comparados": res.total_pares,
        "aderencia_pct": res.aderencia,
        "status_regras": res.status_geral,
        "divergencias": [
            {
                "id": d.id, "tipo": d.tipo.rotulo, "severidade": d.severidade.value,
                "pai": d.pai_exibicao, "codigo": d.codigo_exibicao, "descricao": d.descricao,
                "desenho": d.valor_desenho, "erp": d.valor_erp, "detalhe": d.mensagem,
                "sugestao_heuristica": {"causa": d.causa_provavel, "acao": d.acao_recomendada},
            }
            for d in divs
        ],
    }
    if len(res.divergencias) > limite:
        entrada["aviso"] = f"Lista truncada: {len(res.divergencias) - limite} divergências não enviadas."
    return json.dumps(entrada, ensure_ascii=False, indent=1)


def analisar_com_claude(res: ResultadoVerificacao, cfg: ConfigIA) -> AnaliseIA:
    import anthropic

    client = anthropic.Anthropic()
    resposta = client.beta.messages.create(
        model=cfg.modelo,
        max_tokens=16000,
        system=PROMPT_SISTEMA,
        messages=[{
            "role": "user",
            "content": "Resultado da verificação de estrutura:\n\n" + _montar_entrada(res, cfg.max_divergencias_enviadas),
        }],
        output_config={"effort": cfg.esforco, "format": {"type": "json_schema", "schema": SCHEMA}},
        # Se o modelo principal recusar, a API reexecuta no modelo de fallback.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if resposta.stop_reason == "refusal":
        raise RuntimeError("o modelo recusou a solicitação")
    if resposta.stop_reason == "max_tokens":
        raise RuntimeError("resposta truncada (max_tokens)")

    texto = next(b.text for b in resposta.content if b.type == "text")
    dados = json.loads(texto)

    por_id = {a["id"]: a for a in dados["analises"]}
    for d in res.divergencias:
        a = por_id.get(d.id)
        if a:
            d.causa_provavel = a["causa_provavel"]
            d.acao_recomendada = a["acao_recomendada"]
            d.confianca = a["confianca"]

    return AnaliseIA(
        modo="claude",
        modelo=resposta.model,
        resumo_executivo=dados["resumo_executivo"],
        prioridades=dados["prioridades"][:5],
        observacoes=dados["padroes_identificados"],
    )


def analisar(res: ResultadoVerificacao, cfg: ConfigIA) -> AnaliseIA:
    """Roda a heurística sempre e, conforme o modo, refina com o Claude."""
    base = analisar_heuristica(res)
    if cfg.modo == "heuristica" or not res.divergencias:
        return base

    import anthropic

    try:
        return analisar_com_claude(res, cfg)
    except anthropic.AuthenticationError as e:
        motivo = f"credencial inválida ({e.status_code})"
    except anthropic.RateLimitError:
        motivo = "limite de requisições atingido"
    except anthropic.APIStatusError as e:
        motivo = f"erro da API ({e.status_code})"
    except anthropic.APIConnectionError:
        motivo = "sem conexão com a API"
    except anthropic.AnthropicError as e:
        motivo = f"Claude indisponível: {e}"
    except TypeError as e:  # o SDK não encontrou nenhuma credencial
        if "authentication" not in str(e):
            raise
        motivo = "nenhuma credencial do Claude configurada"
    except (RuntimeError, json.JSONDecodeError, KeyError) as e:
        motivo = f"resposta inválida: {e}"

    if cfg.modo == "claude":
        raise RuntimeError(f"Análise com Claude falhou: {motivo}")
    log.warning("Análise com Claude indisponível (%s). Usando heurística local.", motivo)
    base.observacoes.append(f"Análise feita pela heurística local ({motivo}).")
    return base
