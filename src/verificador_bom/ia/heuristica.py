"""Análise local (sem IA generativa): causa provável e ação por tipo de divergência.

Serve de base de conhecimento do PCP/Engenharia e de fallback quando não há
credencial da API. A camada Claude recebe estas mesmas sugestões como ponto
de partida e as refina com o contexto do produto.
"""

from __future__ import annotations

from ..modelos import AnaliseIA, ResultadoVerificacao
from ..modelos import TipoDivergencia as T

CONHECIMENTO: dict[T, tuple[str, str]] = {
    T.ITEM_AUSENTE_ERP: (
        "Alteração de engenharia (ECN) liberada no desenho e ainda não replicada na estrutura do ERP.",
        "Engenharia de produto: incluir o componente na estrutura do ERP ou justificar a exclusão.",
    ),
    T.ITEM_SEM_CADASTRO: (
        "Item novo criado no PDM sem abertura de cadastro no ERP (ou código digitado errado no desenho).",
        "Cadastro: abrir o código no ERP com unidade, tipo e conta corretos antes de liberar a OP.",
    ),
    T.ITEM_AUSENTE_DESENHO: (
        "Item herdado de revisão anterior, ou item de processo (consumível, matéria-prima) não previsto no desenho.",
        "Engenharia: confirmar se o item deve sair da estrutura; se for de processo, classificar o tipo "
        "no ERP para ser ignorado pela verificação.",
    ),
    T.ITEM_FORA_VIGENCIA: (
        "Data de fim de vigência encerrada por engano, ou substituição programada que ainda não deveria valer.",
        "PCP: revisar datas de início/fim do componente na estrutura.",
    ),
    T.QUANTIDADE_DIVERGENTE: (
        "Quantidade alterada no projeto sem atualizar o ERP, perda de processo embutida na quantidade "
        "ou erro de digitação.",
        "PCP + Engenharia: validar a quantidade correta; se a diferença for perda, lançar no campo de perda.",
    ),
    T.UNIDADE_DIVERGENTE: (
        "Item cadastrado com unidade de estoque diferente da unidade usada no projeto.",
        "Cadastro: incluir fator de conversão no YAML ou corrigir a unidade do produto no ERP.",
    ),
    T.REVISAO_DIVERGENTE: (
        "Revisão do desenho avançou e o cadastro do ERP não foi atualizado (ou o contrário).",
        "Engenharia: atualizar a revisão vigente no ERP e conferir se a estrutura acompanha a revisão.",
    ),
    T.DESCRICAO_DIVERGENTE: (
        "Descrição abreviada de forma diferente ou código reaproveitado para outro item.",
        "Cadastro: padronizar a descrição; se o item for outro, tratar como código trocado.",
    ),
    T.MATERIAL_DIVERGENTE: (
        "Material especificado no desenho difere do material cadastrado: risco de compra ou corte errado.",
        "Engenharia: confirmar a especificação e corrigir o cadastro antes da próxima compra.",
    ),
    T.ITEM_DUPLICADO: (
        "Mesma peça lançada em duas linhas (normal em desenho com posições diferentes; suspeito no ERP).",
        "PCP: consolidar em uma linha no ERP ou confirmar que as quantidades somadas estão corretas.",
    ),
    T.CODIGO_PROVAVELMENTE_TROCADO: (
        "Componente substituído por código similar (outra bitola, fornecedor ou revisão antiga).",
        "Engenharia: definir qual código é o correto e corrigir a fonte errada. Prioridade alta: "
        "gera compra e separação do item errado.",
    ),
}


def analisar_heuristica(res: ResultadoVerificacao) -> AnaliseIA:
    for d in res.divergencias:
        causa, acao = CONHECIMENTO[d.tipo]
        d.causa_provavel = d.causa_provavel or causa
        d.acao_recomendada = d.acao_recomendada or acao
        d.confianca = d.confianca or "media"

    sev = res.contagem_por_severidade()
    if not res.divergencias:
        resumo = (
            f"A estrutura do {res.produto_exibicao} está aderente entre desenho e ERP "
            f"({res.total_pares} pares comparados). Liberada para produção."
        )
    else:
        grave = res.divergencias[0]  # já ordenadas por severidade
        resumo = (
            f"{res.produto_exibicao}: {len(res.divergencias)} divergência(s) em {res.total_pares} pares comparados, "
            f"aderência de {res.aderencia:.1f}%. {sev['critica']} crítica(s) e {sev['alta']} alta(s). "
            f"Ponto mais grave: {grave.tipo.rotulo} em {grave.codigo_exibicao} (pai {grave.pai_exibicao}). "
            f"Status: {res.status_geral}."
        )
    prioridades = [
        f"[{d.severidade.rotulo}] {d.codigo_exibicao} (pai {d.pai_exibicao}): {d.tipo.rotulo}"
        for d in res.divergencias if d.severidade.value in ("critica", "alta")
    ][:5]
    return AnaliseIA(modo="heuristica", resumo_executivo=resumo, prioridades=prioridades)
