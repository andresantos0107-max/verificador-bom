import pytest

from verificador_bom.normalizacao import Normalizador


@pytest.fixture()
def norm(cfg):
    return Normalizador(cfg)


@pytest.mark.parametrize("entrada,esperado", [
    ("CH-1020.3", "CH10203"), (" ch 1020/3 ", "CH10203"), ("PC-M12", "PCM12"),
])
def test_codigo(norm, entrada, esperado):
    assert norm.codigo(entrada) == esperado


def test_de_para_so_quando_pedido(norm):
    assert norm.codigo("PF-M12X40", aplicar_de_para=True) == "300145"
    assert norm.codigo("PF-M12X40") == "PFM12X40"


@pytest.mark.parametrize("un,esperado", [("PÇ", "PC"), ("un", "PC"), ("MT", "M"), ("KGS", "KG"), ("XYZ", "XYZ")])
def test_unidade_sinonimos(norm, un, esperado):
    assert norm.unidade(un) == esperado


def test_conversao(norm):
    assert norm.converter(1200, "MM", "M") == pytest.approx(1.2)
    assert norm.converter(1.2, "M", "MM") == pytest.approx(1200)
    assert norm.converter(500, "G", "KG") == pytest.approx(0.5)
    assert norm.converter(1, "M", "PC") is None


@pytest.mark.parametrize("rev,esperado", [("REV. 02", "2"), ("b", "B"), ("R3", "3"), ("", "")])
def test_revisao(rev, esperado):
    assert Normalizador.revisao(rev) == esperado


def test_ignorados(norm):
    assert norm.ignorado("REF0001")
    assert not norm.ignorado("CH10203")
