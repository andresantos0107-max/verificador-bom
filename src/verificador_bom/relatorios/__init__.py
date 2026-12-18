"""Geração dos relatórios: HTML (leitura), Excel (trabalho) e JSON (integração)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from jinja2 import Environment, PackageLoader, select_autoescape
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from ..config import Config
from ..modelos import ResultadoVerificacao
from ..regras import fmt_qtd

CORES_SEV = {"critica": "FEE4E2", "alta": "FFEAD5", "media": "FEF0C7", "baixa": "D1E9FF", "info": "F2F4F7"}


def gerar_relatorios(resultados: list[ResultadoVerificacao], cfg: Config, pasta: Path | None = None) -> list[Path]:
    pasta = pasta or cfg.caminho(cfg.saida.pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    nome = resultados[0].produto if len(resultados) == 1 else "consolidado"
    carimbo = datetime.now().strftime("%Y%m%d_%H%M")
    base = pasta / f"verificacao_{nome}_{carimbo}"
    saidas = []
    if "html" in cfg.saida.formatos:
        saidas.append(gerar_html(resultados, cfg, base.with_suffix(".html")))
    if "xlsx" in cfg.saida.formatos:
        saidas.append(gerar_excel(resultados, base.with_suffix(".xlsx")))
    if "json" in cfg.saida.formatos:
        saidas.append(gerar_json(resultados, base.with_suffix(".json")))
    return saidas


# --------------------------------------------------------------------- HTML
def renderizar_html(resultados: list[ResultadoVerificacao], cfg: Config) -> str:
    env = Environment(
        loader=PackageLoader("verificador_bom", "relatorios/templates"),
        autoescape=select_autoescape(["html", "j2"]),
    )
    tpl = env.get_template("relatorio.html.j2")
    return tpl.render(
        resultados=resultados,
        titulo=", ".join(r.produto_exibicao for r in resultados),
        empresa=cfg.empresa,
        modo=cfg.comparacao.modo.replace("_", " "),
        data_ref=cfg.comparacao.data_ref.strftime("%d/%m/%Y"),
        gerado_em=datetime.now().strftime("%d/%m/%Y %H:%M"),
        fmt=lambda q: "—" if q is None else fmt_qtd(q),
    )


def gerar_html(resultados, cfg, caminho: Path) -> Path:
    caminho.write_text(renderizar_html(resultados, cfg), encoding="utf-8")
    return caminho


# -------------------------------------------------------------------- Excel
def _tabela(ws, nome: str, cabecalho: list[str], linhas: list[list], larguras: list[int]):
    ws.append(cabecalho)
    for l in linhas:
        ws.append(l)
    for i, w in enumerate(larguras, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    if linhas:
        ref = f"A1:{get_column_letter(len(cabecalho))}{len(linhas) + 1}"
        t = Table(displayName=nome, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
        ws.add_table(t)
    ws.freeze_panes = "A2"
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)


def gerar_excel(resultados: list[ResultadoVerificacao], caminho: Path | BinaryIO) -> Path | BinaryIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    _tabela(ws, "Resumo",
            ["Produto", "Descrição", "Rev. desenho", "Rev. ERP", "Pares", "Aderência %", "Críticas",
             "Altas", "Médias", "Baixas", "Total", "Status", "Resumo da análise"],
            [[r.produto_exibicao, r.descricao_produto, r.revisao_desenho, r.revisao_erp, r.total_pares, r.aderencia,
              *(r.contagem_por_severidade()[k] for k in ("critica", "alta", "media", "baixa")),
              len(r.divergencias), r.status_geral, r.analise.resumo_executivo if r.analise else ""]
             for r in resultados],
            [12, 32, 12, 10, 8, 12, 9, 8, 8, 8, 8, 22, 90])

    ws = wb.create_sheet("Divergências")
    linhas = [[d.id, r.produto_exibicao, d.severidade.rotulo, d.tipo.rotulo, d.pai_exibicao, d.codigo_exibicao, d.descricao,
               d.valor_desenho, d.valor_erp, d.mensagem, d.causa_provavel, d.acao_recomendada, d.confianca,
               "", ""]
              for r in resultados for d in r.divergencias]
    _tabela(ws, "Divergencias",
            ["ID", "Produto", "Severidade", "Tipo", "Pai", "Componente", "Descrição", "Desenho", "ERP",
             "Detalhe", "Causa provável", "Ação recomendada", "Confiança", "Responsável", "Status tratativa"],
            linhas, [7, 10, 11, 28, 10, 12, 30, 18, 18, 50, 50, 50, 11, 16, 16])
    sev_por_rotulo = {d.severidade.rotulo: d.severidade.value for r in resultados for d in r.divergencias}
    for row in ws.iter_rows(min_row=2, min_col=3, max_col=3):
        for c in row:
            c.fill = PatternFill("solid", fgColor=CORES_SEV.get(sev_por_rotulo.get(c.value, ""), "FFFFFF"))
            c.font = Font(bold=True)

    ws = wb.create_sheet("Comparativo")
    rot = {"ok": "OK", "divergente": "Divergente", "so_desenho": "Só no desenho", "so_erp": "Só no ERP"}
    _tabela(ws, "Comparativo",
            ["Produto", "Pai", "Componente", "Descrição", "Qtd desenho", "UN desenho", "Qtd ERP", "UN ERP",
             "Rev desenho", "Rev ERP", "Situação"],
            [[r.produto_exibicao, c.pai_exibicao, c.codigo_exibicao, c.descricao, c.qtd_desenho, c.un_desenho, c.qtd_erp, c.un_erp,
              c.rev_desenho, c.rev_erp, rot[c.status]] for r in resultados for c in r.comparativo],
            [10, 10, 12, 34, 12, 11, 12, 9, 11, 9, 14])
    wb.save(caminho)
    return caminho


# --------------------------------------------------------------------- JSON
def resultado_para_dict(r: ResultadoVerificacao) -> dict:
    return {
        "produto": r.produto,
        "produto_exibicao": r.produto_exibicao,
        "descricao": r.descricao_produto,
        "revisao_desenho": r.revisao_desenho,
        "revisao_erp": r.revisao_erp,
        "gerado_em": r.gerado_em.isoformat(timespec="seconds"),
        "status": r.status_geral,
        "aderencia_pct": r.aderencia,
        "indice_risco": r.indice_risco,
        "pares_comparados": r.total_pares,
        "severidades": r.contagem_por_severidade(),
        "analise": asdict(r.analise) if r.analise else None,
        "divergencias": [d.to_dict() for d in r.divergencias],
        "comparativo": [asdict(c) for c in r.comparativo],
    }


def gerar_json(resultados, caminho: Path) -> Path:
    caminho.write_text(
        json.dumps([resultado_para_dict(r) for r in resultados], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return caminho
