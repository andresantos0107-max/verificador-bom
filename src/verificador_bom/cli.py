"""Linha de comando.

    verificador-bom verificar                    # todos os conjuntos
    verificador-bom verificar -p CJ-1000 -p CJ-2000
    verificador-bom verificar --sem-ia --modo explodido
    verificador-bom produtos
    verificador-bom gerar-exemplo
"""

from __future__ import annotations

import logging
import runpy
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from .config import carregar_config
from .relatorios import gerar_relatorios
from .servico import executar

app = typer.Typer(add_completion=False, help="Verificador de estrutura (BOM): desenho x ERP, com análise por IA.")
console = Console()

COR_STATUS = {"BLOQUEADO": "bold red", "ATENÇÃO": "bold dark_orange", "LIBERADO COM RESSALVAS": "yellow", "LIBERADO": "bold green"}
COR_SEV = {"critica": "red", "alta": "dark_orange", "media": "yellow", "baixa": "cyan", "info": "white"}

OpcConfig = typer.Option(Path("config/parametros.yaml"), "--config", "-c", help="Arquivo de parametrização YAML.")


@app.command()
def verificar(
    config: Path = OpcConfig,
    produto: list[str] | None = typer.Option(None, "--produto", "-p", help="Código do conjunto (repita para vários)."),
    sem_ia: bool = typer.Option(False, "--sem-ia", help="Usa só a heurística local, sem chamar o Claude."),
    modo: str | None = typer.Option(None, help="Sobrescreve o modo: por_nivel | explodido."),
    saida: Path | None = typer.Option(None, help="Pasta de saída dos relatórios."),
    detalhar: bool = typer.Option(True, help="Lista as divergências no terminal."),
):
    """Compara desenho x ERP e gera os relatórios."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    cfg = carregar_config(config)
    if modo:
        cfg.comparacao.modo = modo
    with console.status("Verificando estruturas..."):
        resultados = executar(cfg, produto, usar_ia=not sem_ia)

    t = Table(title="Resultado da verificação", header_style="bold")
    for col in ("Produto", "Pares", "Aderência", "Crít.", "Altas", "Total", "Status", "Análise"):
        t.add_column(col, justify="right" if col in ("Pares", "Aderência", "Crít.", "Altas", "Total") else "left")
    for r in resultados:
        s = r.contagem_por_severidade()
        t.add_row(r.produto_exibicao, str(r.total_pares), f"{r.aderencia:.1f}%", str(s["critica"]), str(s["alta"]),
                  str(len(r.divergencias)), f"[{COR_STATUS[r.status_geral]}]{r.status_geral}[/]",
                  r.analise.modo if r.analise else "-")
    console.print(t)

    if detalhar:
        for r in resultados:
            if not r.divergencias:
                continue
            console.rule(f"[bold]{r.produto_exibicao}[/] {r.descricao_produto}")
            if r.analise:
                console.print(f"[italic]{r.analise.resumo_executivo}[/]\n")
            for d in r.divergencias:
                console.print(f"  [{COR_SEV[d.severidade.value]}]{d.severidade.rotulo:<8}[/] {d.id} "
                              f"[bold]{d.codigo_exibicao}[/] (pai {d.pai_exibicao}) · {d.tipo.rotulo}: {d.mensagem}")

    arquivos = gerar_relatorios(resultados, cfg, saida)
    console.print("\n[bold]Relatórios gerados:[/]")
    for a in arquivos:
        console.print(f"  • {a}")
    if any(r.status_geral == "BLOQUEADO" for r in resultados):
        raise typer.Exit(code=2)  # útil em pipeline: falha se houver divergência crítica


@app.command()
def produtos(config: Path = OpcConfig):
    """Lista os conjuntos com desenho disponível."""
    from .comparador import Verificador

    v = Verificador(carregar_config(config))
    for p in v.produtos():
        cad = v.erp.produto(p) or {}
        console.print(f"{p:<12} {cad.get('descricao', '[red](sem cadastro no ERP)[/]')}")


@app.command("gerar-exemplo")
def gerar_exemplo(destino: Path = typer.Option(Path("dados/exemplo"), help="Pasta de destino.")):
    """Recria a massa de dados fictícia (desenhos CSV + banco SQLite do ERP)."""
    script = Path(__file__).resolve().parents[2] / "scripts" / "gerar_dados_exemplo.py"
    sys.argv = [str(script), str(destino)]
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    app()
