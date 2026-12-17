import json

from openpyxl import load_workbook

from verificador_bom.relatorios import gerar_relatorios
from verificador_bom.servico import executar


def test_gera_os_tres_formatos(cfg, tmp_path):
    resultados = executar(cfg, usar_ia=False)
    arquivos = gerar_relatorios(resultados, cfg, tmp_path / "saida")
    assert sorted(a.suffix for a in arquivos) == [".html", ".json", ".xlsx"]

    html = next(a for a in arquivos if a.suffix == ".html").read_text(encoding="utf-8")
    assert "CJ1000" in html and "BLOQUEADO" in html

    dados = json.loads(next(a for a in arquivos if a.suffix == ".json").read_text(encoding="utf-8"))
    assert [d["produto"] for d in dados] == ["CJ1000", "CJ2000", "CJ3000"]

    wb = load_workbook(next(a for a in arquivos if a.suffix == ".xlsx"))
    assert wb.sheetnames == ["Resumo", "Divergências", "Comparativo"]
    assert wb["Divergências"].max_row == 1 + sum(len(r.divergencias) for r in resultados)
