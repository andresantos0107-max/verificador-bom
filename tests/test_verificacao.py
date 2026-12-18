"""Testes ponta a ponta contra o gabarito das divergências plantadas."""

import pytest

from gerar_dados_exemplo import GABARITO
from verificador_bom.comparador import Verificador
from verificador_bom.modelos import TipoDivergencia
from verificador_bom.servico import executar


def _assinatura(res):
    return {(d.tipo.value, d.pai, d.codigo) for d in res.divergencias}


@pytest.mark.parametrize("produto", list(GABARITO))
def test_detecta_exatamente_o_gabarito(cfg, produto):
    res = Verificador(cfg).verificar(produto)
    assert _assinatura(res) == GABARITO[produto]


def test_produtos_lista_so_conjuntos_de_topo(cfg):
    v = Verificador(cfg)
    assert v.produtos() == ["CJ1000", "CJ2000", "CJ3000"]
    assert "SC2100" in v.produtos(apenas_topo=False)


def test_status_e_aderencia(cfg):
    v = Verificador(cfg)
    assert v.verificar("CJ-3000").status_geral == "LIBERADO"
    assert v.verificar("CJ-3000").aderencia == 100.0
    assert v.verificar("CJ-1000").status_geral == "BLOQUEADO"


def test_desligar_regra(cfg):
    cfg.regras[TipoDivergencia.DESCRICAO_DIVERGENTE].ativa = False
    res = Verificador(cfg).verificar("CJ1000")
    assert not any(d.tipo == TipoDivergencia.DESCRICAO_DIVERGENTE for d in res.divergencias)


def test_tolerancia_de_quantidade(cfg):
    cfg.regras[TipoDivergencia.QUANTIDADE_DIVERGENTE].tolerancia_relativa = 0.30  # 30%
    res = Verificador(cfg).verificar("CJ2000")
    qtd = {d.codigo for d in res.divergencias if d.tipo == TipoDivergencia.QUANTIDADE_DIVERGENTE}
    assert qtd == {"RT3552"}  # óleo (+25%) passa a ser tolerado; retentor (-50%) não


def test_sem_casamento_de_trocados_gera_duas_divergencias(cfg):
    cfg.regras[TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO].ativa = False
    sig = _assinatura(Verificador(cfg).verificar("CJ1000"))
    assert ("item_ausente_erp", "CJ1000", "PCM12") in sig
    assert ("item_ausente_desenho", "CJ1000", "PCM10") in sig


def test_modo_explodido_soma_niveis(cfg):
    cfg.comparacao.modo = "explodido"
    res = Verificador(cfg).verificar("CJ1000")
    assert all(c.pai == "CJ1000" for c in res.comparativo)
    nerv = next(c for c in res.comparativo if c.codigo == "NV0101")
    assert (nerv.qtd_desenho, nerv.qtd_erp) == (4, 2)


def test_heuristica_preenche_acao(cfg):
    (res,) = executar(cfg, ["CJ1000"], usar_ia=False)
    assert res.analise.modo == "heuristica"
    assert all(d.acao_recomendada and d.causa_provavel for d in res.divergencias)
    assert [d.id for d in res.divergencias][:2] == ["D001", "D002"]


def test_relatorio_mostra_codigo_como_na_fonte(cfg):
    res = Verificador(cfg).verificar("CJ1000")
    assert res.produto_exibicao == "CJ-1000"
    trocado = next(d for d in res.divergencias if d.tipo == TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO)
    assert (trocado.codigo, trocado.codigo_exibicao) == ("PCM12", "PC-M12")
    assert "PC-M12" in trocado.mensagem
    chapa = next(c for c in res.comparativo if c.codigo == "CH10203")
    assert (chapa.codigo_exibicao, chapa.pai_exibicao) == ("CH-1020.3", "SC-1100")
