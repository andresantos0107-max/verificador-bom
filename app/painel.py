"""Painel interativo do verificador.

    streamlit run app/painel.py
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from verificador_bom.comparador import Verificador
from verificador_bom.config import carregar_config
from verificador_bom.modelos import Severidade, TipoDivergencia
from verificador_bom.relatorios import gerar_excel, renderizar_html
from verificador_bom.servico import executar

st.set_page_config(page_title="Verificador de Estrutura BOM", page_icon="🔩", layout="wide")

CORES = {"critica": "#fee4e2", "alta": "#ffead5", "media": "#fef0c7", "baixa": "#d1e9ff", "info": "#f2f4f7"}

st.title("🔩 Verificador de Estrutura · Desenho × ERP")
st.caption(
    "Compara a lista de materiais do **desenho** (CAD/PDM) com a **estrutura do ERP**, aponta cada divergência "
    "com severidade e sugere causa e ação. Dados de exemplo fictícios · "
    "[código no GitHub](https://github.com/andresantos0107-max/verificador-bom)"
)

# ------------------------------------------------------------------ parâmetros
with st.sidebar:
    st.header("Parâmetros")
    try:
        cfg = carregar_config(RAIZ / "config" / "parametros.yaml")
    except Exception as e:  # noqa: BLE001
        st.error(f"Configuração inválida: {e}")
        st.stop()

    verificador = Verificador(cfg)
    produtos_disp = verificador.produtos()
    produtos = st.multiselect("Conjuntos", produtos_disp, default=produtos_disp,
                              format_func=verificador.desenho.nome_original)
    cfg.comparacao.modo = st.radio("Modo de comparação", ["por_nivel", "explodido"],
                                   format_func=lambda m: "Por nível (pai/filho)" if m == "por_nivel" else "Explodido (total)")
    cfg.ia.modo = st.selectbox("Análise", ["auto", "claude", "heuristica"],
                               format_func={"auto": "Automática (Claude se houver credencial)",
                                            "claude": "Claude (obrigatório)", "heuristica": "Só heurística local"}.get)

    with st.expander("Tolerâncias e regras"):
        rq = cfg.regra(TipoDivergencia.QUANTIDADE_DIVERGENTE)
        rq.tolerancia_relativa = st.slider("Tolerância de quantidade (%)", 0, 30,
                                           int(100 * float(rq.param("tolerancia_relativa", 0.02)))) / 100
        rd = cfg.regra(TipoDivergencia.DESCRICAO_DIVERGENTE)
        rd.similaridade_minima = st.slider("Similaridade mínima de descrição", 0, 100,
                                           int(rd.param("similaridade_minima", 70)))
        for tipo in TipoDivergencia:
            r = cfg.regra(tipo)
            r.ativa = st.checkbox(tipo.rotulo, value=r.ativa, key=f"on_{tipo.value}")
            cfg.regras[tipo] = r

    rodar = st.button("▶ Verificar", type="primary", width="stretch")

# Na primeira visita já mostra o resultado; depois, só ao clicar em Verificar
if rodar or "resultados" not in st.session_state:
    with st.spinner("Comparando estruturas e analisando divergências..."):
        st.session_state.resultados = executar(cfg, produtos)
resultados = st.session_state.resultados

# ------------------------------------------------------------------ visão geral
st.subheader("Visão geral")
geral = pd.DataFrame([{
    "Produto": r.produto_exibicao, "Descrição": r.descricao_produto, "Pares": r.total_pares,
    "Aderência %": r.aderencia, **{s.rotulo: r.contagem_por_severidade()[s.value] for s in Severidade if s != Severidade.INFO},
    "Status": r.status_geral,
} for r in resultados])
st.dataframe(geral, hide_index=True, width="stretch",
             column_config={"Aderência %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.1f%%")})

c1, c2 = st.columns(2)
c1.download_button("⬇ Relatório HTML", renderizar_html(resultados, cfg), "verificacao_bom.html", "text/html")
xlsx = io.BytesIO()
gerar_excel(resultados, xlsx)
c2.download_button("⬇ Planilha Excel", xlsx.getvalue(), "verificacao_bom.xlsx")

# ------------------------------------------------------------------ por produto
for r in resultados:
    st.divider()
    st.subheader(f"{r.produto_exibicao} · {r.descricao_produto}")
    s = r.contagem_por_severidade()
    cor = {"BLOQUEADO": "red", "ATENÇÃO": "orange", "LIBERADO COM RESSALVAS": "orange", "LIBERADO": "green"}
    st.markdown(f"Status: :{cor[r.status_geral]}-badge[**{r.status_geral}**]")
    k = st.columns(4)
    k[0].metric("Aderência", f"{r.aderencia:.1f}%")
    k[1].metric("Divergências", len(r.divergencias))
    k[2].metric("Críticas", s["critica"])
    k[3].metric("Revisão desenho / ERP", f"{r.revisao_desenho or '—'} / {r.revisao_erp or '—'}")

    if r.analise:
        origem = f"Claude ({r.analise.modelo})" if r.analise.modo == "claude" else "heurística local"
        with st.container(border=True):
            st.markdown(f"**Análise** · _{origem}_\n\n{r.analise.resumo_executivo}")
            if r.analise.prioridades:
                st.markdown("**Prioridades**\n" + "\n".join(f"{i}. {p}" for i, p in enumerate(r.analise.prioridades, 1)))
            for o in r.analise.observacoes:
                st.caption(o)

    if r.divergencias:
        df = pd.DataFrame([d.to_dict() for d in r.divergencias])
        df = df[["id", "severidade", "severidade_rotulo", "tipo_rotulo", "pai_exibicao", "codigo_exibicao", "descricao",
                 "valor_desenho", "valor_erp", "mensagem", "acao_recomendada"]]
        estilo = df.drop(columns="severidade").style.apply(
            lambda row, df=df: [f"background-color: {CORES[df.loc[row.name, 'severidade']]}" if c == "severidade_rotulo" else ""
                         for c in row.index], axis=1)
        st.dataframe(estilo, hide_index=True, width="stretch", column_config={
            "id": "ID", "severidade_rotulo": "Severidade", "tipo_rotulo": "Tipo", "pai_exibicao": "Pai",
            "codigo_exibicao": "Componente", "descricao": "Descrição", "valor_desenho": "Desenho", "valor_erp": "ERP",
            "mensagem": st.column_config.TextColumn("Detalhe", width="large"),
            "acao_recomendada": st.column_config.TextColumn("Ação recomendada", width="large"),
        })
    with st.expander("Comparativo lado a lado"):
        comp = pd.DataFrame([c.__dict__ for c in r.comparativo]).drop(columns=["pai", "codigo"])
        st.dataframe(comp, hide_index=True, width="stretch", column_config={
            "pai_exibicao": "Pai", "codigo_exibicao": "Componente", "descricao": "Descrição",
            "qtd_desenho": "Qtd desenho", "un_desenho": "UN", "qtd_erp": "Qtd ERP", "un_erp": "UN ERP",
            "rev_desenho": "Rev desenho", "rev_erp": "Rev ERP", "status": "Situação"})
