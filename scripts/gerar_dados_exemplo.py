"""Gera a massa de dados de exemplo (fictícia) usada no protótipo.

* dados/exemplo/desenhos/*.csv  -> listas de materiais como exportadas do PDM
* dados/exemplo/erp_exemplo.db  -> banco SQLite imitando o cadastro do ERP
* dados/exemplo/de_para_codigos.csv

As divergências foram plantadas de propósito, cobrindo todas as regras.
O gabarito está em GABARITO, usado também pelos testes automatizados.

Uso:  python scripts/gerar_dados_exemplo.py [pasta_destino]
"""

from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

CABECALHO = ["ITEM", "Nº DA PEÇA", "DESCRIÇÃO", "QTD.", "UN", "MATERIAL", "REV"]

# ----------------------------------------------------------------- DESENHOS
DESENHOS: dict[str, list[list[str]]] = {
    # Suporte do motor: concentra a maioria das divergências
    "CJ-1000": [
        ["1", "SC-1100", "SUBCONJ. BASE SOLDADA", "1", "PÇ", "", "B"],
        ["1.1", "CH-1020.3", 'CHAPA BASE 3/8" 300X200', "1", "PÇ", "ASTM A36", "A"],
        ["1.2", "TB-5030", "TUBO QUADRADO 50X30X2", "1200", "MM", "SAE 1020", ""],
        ["1.3", "NV-0101", 'NERVURA REFORÇO 1/4"', "4", "PÇ", "ASTM A36", "A"],
        ["2", "PF-M12X40", "PARAFUSO SEXT. M12X40 8.8 ZINC.", "4", "PÇ", "", ""],
        ["3", "AR-M12", "ARRUELA LISA M12 ZINC.", "8", "PÇ", "", ""],
        ["4", "PC-M12", "PORCA SEXT. M12 CL8 ZINC.", "4", "PÇ", "", ""],
        ["5", "CX-4410", 'CHAPA SUPORTE MOTOR 1/2"', "2", "PÇ", "ASTM A572 GR50", "C"],
        ["6", "BC-0055", "BUCHA ESPAÇADORA D30", "4", "PÇ", "NYLON 6.0", "A"],
        ["7", "PN-7781", "PINO GUIA D12X60", "2", "PÇ", "SAE 1045", "A"],
        ["8", "CB-0012", 'CABO DE AÇO 3/16"', "2,5", "M", "", ""],
        ["9", "REF-0001", "VER NOTA DE MONTAGEM", "1", "PÇ", "", ""],
    ],
    # Redutor: subconjunto desenhado em arquivo próprio (SC-2100)
    "CJ-2000": [
        ["1", "CX-2010", "CARCAÇA FUNDIDA RD-40", "1", "PÇ", "FOFO GG-25", "B"],
        ["2", "SC-2100", "EIXO DE SAÍDA MONTADO", "1", "PÇ", "", "A"],
        ["3", "EG-2201", "EIXO PINHÃO Z=14", "1", "PÇ", "SAE 4140", "A"],
        ["4", "RL-6205", "ROLAMENTO 6205-2RS", "2", "PÇ", "", ""],
        ["5", "RT-3552", "RETENTOR 35X52X7", "2", "PÇ", "NBR", ""],
        ["6", "OL-220", "ÓLEO ISO VG 220", "1,2", "L", "", ""],
        ["7", "PF-M8X25", "PARAFUSO SEXT. M8X25 8.8", "12", "PÇ", "", ""],
    ],
    "SC-2100": [
        ["1", "EX-2101", "EIXO SAÍDA D35", "1", "PÇ", "SAE 4140", "B"],
        ["2", "EG-2102", "ENGRENAGEM COROA Z=56 M2", "1", "PÇ", "SAE 8620", "A"],
        ["3", "RL-6207", "ROLAMENTO 6207-2RS", "2", "PÇ", "", ""],
        ["4", "CV-8740", "CHAVETA 8X7X40", "1", "PÇ", "SAE 1045", ""],
    ],
    # Tampa de inspeção: estrutura 100% aderente (caso de controle)
    "CJ-3000": [
        ["1", "TP-3001", "TAMPA INSPEÇÃO 150X150", "1", "PÇ", "ASTM A36", "A"],
        ["2", "JT-3002", "JUNTA PAPELÃO HIDRÁULICO 150X150", "1", "PÇ", "", "A"],
        ["3", "PF-M6X16", "PARAFUSO SEXT. M6X16 8.8", "4", "PÇ", "", ""],
    ],
}

REVISOES_DESENHO = {"CJ-1000": "C", "CJ-2000": "B", "SC-2100": "A", "CJ-3000": "A"}

DE_PARA = [("PF-M12X40", "300145")]  # parafuso cadastrado com código do fornecedor

# ---------------------------------------------------------------------- ERP
# codigo, descricao, unidade, revisao, material, tipo
PRODUTOS = [
    ("CJ1000", "CONJUNTO SUPORTE DO MOTOR", "PC", "C", "", "PA"),
    ("SC1100", "SUBCONJ. BASE SOLDADA", "PC", "B", "", "PI"),
    ("CH10203", "CHAPA LATERAL ESQUERDA", "PC", "A", "ASTM A36", "PI"),
    ("TB5030", "TUBO QUADRADO 50X30X2", "M", "", "SAE 1020", "MP"),
    ("NV0101", 'NERVURA REFORCO 1/4"', "PC", "A", "ASTM A-36", "PI"),
    ("300145", "PARAFUSO SEXT. M12X40 8.8 ZINC.", "PC", "", "", "PC"),
    ("ARM12", "ARRUELA LISA M12 ZINC.", "PC", "", "", "PC"),
    ("PCM10", "PORCA SEXT. M10 CL8 ZINC.", "PC", "", "", "PC"),
    ("PCM12", "PORCA SEXT. M12 CL8 ZINC.", "PC", "", "", "PC"),
    ("CX4410", 'CHAPA SUPORTE MOTOR 1/2"', "PC", "B", "ASTM A36", "PI"),
    ("PN7781", "PINO GUIA D12X60", "PC", "A", "SAE 1045", "PI"),
    ("CB0012", 'CABO DE ACO 3/16"', "PC", "", "", "PC"),
    ("AN0022", "ANEL ELASTICO EXTERNO 25MM", "PC", "", "", "PC"),
    ("MP0375", 'CHAPA ASTM A36 3/8"', "KG", "", "ASTM A36", "MP"),
    ("ET0010", "ETIQUETA DE IDENTIFICACAO", "PC", "", "", "EMB"),
    ("TI9001", "TINTA PO EPOXI CINZA", "KG", "", "", "MC"),
    ("CJ2000", "REDUTOR DE ENGRENAGENS RD-40", "PC", "A", "", "PA"),
    ("CX2010", "CARCACA FUNDIDA RD-40", "PC", "B", "FOFO GG-25", "PI"),
    ("SC2100", "EIXO DE SAIDA MONTADO", "PC", "A", "", "PI"),
    ("EG2201", "EIXO PINHAO Z=14", "PC", "A", "SAE 4140", "PI"),
    ("RL6205", "ROLAMENTO 6205-2RS", "PC", "", "", "PC"),
    ("RT3552", "RETENTOR 35X52X7", "PC", "", "NBR", "PC"),
    ("OL220", "OLEO LUBRIFICANTE ISO VG 220", "L", "", "", "PC"),
    ("PFM8X25", "PARAFUSO SEXT. M8X25 8.8", "PC", "", "", "PC"),
    ("EX2101", "EIXO SAIDA D35", "PC", "B", "SAE 4140", "PI"),
    ("EG2120", "ENGRENAGEM COROA Z=58 M2", "PC", "A", "SAE 8620", "PI"),
    ("RL6207", "ROLAMENTO 6207-2RS", "PC", "", "", "PC"),
    ("CV8740", "CHAVETA 8X7X40", "PC", "", "SAE 1045", "PI"),
    ("AN3500", "ANEL ELASTICO EIXO 35", "PC", "", "", "PC"),
    ("CJ3000", "TAMPA DE INSPECAO", "PC", "A", "", "PA"),
    ("TP3001", "TAMPA INSPECAO 150X150", "PC", "A", "ASTM A36", "PI"),
    ("JT3002", "JUNTA PAPELAO HIDRAULICO 150X150", "PC", "A", "", "PC"),
    ("PFM6X16", "PARAFUSO SEXT. M6X16 8.8", "PC", "", "", "PC"),
]

# pai, filho, seq, qtd, un, dt_inicio, dt_fim
ESTRUTURA = [
    ("CJ1000", "SC1100", "010", 1, "PC", "2024-01-01", None),
    ("SC1100", "CH10203", "010", 1, "PC", "2024-01-01", None),
    ("CH10203", "MP0375", "010", 2.35, "KG", "2024-01-01", None),
    ("SC1100", "TB5030", "020", 1.2, "M", "2024-01-01", None),
    ("SC1100", "NV0101", "030", 1, "PC", "2024-01-01", None),
    ("SC1100", "NV0101", "040", 1, "PC", "2024-01-01", None),       # duplicado
    ("CJ1000", "300145", "020", 4, "PC", "2024-01-01", None),
    ("CJ1000", "ARM12", "030", 8, "PC", "2024-01-01", "2025-06-30"),  # vencido
    ("CJ1000", "PCM10", "040", 4, "PC", "2024-01-01", None),          # trocado
    ("CJ1000", "CX4410", "050", 2, "PC", "2024-01-01", None),
    ("CJ1000", "CB0012", "060", 1, "PC", "2024-01-01", None),         # unidade
    ("CJ1000", "AN0022", "070", 2, "PC", "2024-01-01", None),         # só no ERP
    ("CJ1000", "ET0010", "080", 1, "PC", "2024-01-01", None),         # ignorado
    ("CJ1000", "TI9001", "090", 0.15, "KG", "2024-01-01", None),      # ignorado
    ("CJ2000", "CX2010", "010", 1, "PC", "2024-01-01", None),
    ("CJ2000", "SC2100", "020", 1, "PC", "2024-01-01", None),
    ("CJ2000", "EG2201", "030", 1, "PC", "2024-01-01", None),
    ("CJ2000", "RL6205", "040", 2, "PC", "2024-01-01", None),
    ("CJ2000", "RT3552", "050", 1, "PC", "2024-01-01", None),
    ("CJ2000", "OL220", "060", 1.5, "L", "2024-01-01", None),
    ("CJ2000", "PFM8X25", "070", 12, "PC", "2024-01-01", None),
    ("SC2100", "EX2101", "010", 1, "PC", "2024-01-01", None),
    ("SC2100", "EG2120", "020", 1, "PC", "2024-01-01", None),
    ("SC2100", "RL6207", "030", 2, "PC", "2024-01-01", None),
    ("SC2100", "CV8740", "040", 1, "PC", "2024-01-01", None),
    ("SC2100", "AN3500", "050", 1, "PC", "2024-01-01", None),
    ("CJ3000", "TP3001", "010", 1, "PC", "2024-01-01", None),
    ("CJ3000", "JT3002", "020", 1, "PC", "2024-01-01", None),
    ("CJ3000", "PFM6X16", "030", 4, "PC", "2024-01-01", None),
    ("CJ3000", "ET0010", "040", 1, "PC", "2024-01-01", None),
]

# Divergências esperadas (tipo, pai, codigo) com a configuração padrão
GABARITO = {
    "CJ1000": {
        ("descricao_divergente", "SC1100", "CH10203"),
        ("quantidade_divergente", "SC1100", "NV0101"),
        ("item_duplicado", "SC1100", "NV0101"),
        ("material_divergente", "CJ1000", "CX4410"),
        ("revisao_divergente", "CJ1000", "CX4410"),
        ("item_fora_vigencia", "CJ1000", "ARM12"),
        ("codigo_provavelmente_trocado", "CJ1000", "PCM12"),
        ("item_sem_cadastro", "CJ1000", "BC0055"),
        ("item_ausente_erp", "CJ1000", "PN7781"),
        ("unidade_divergente", "CJ1000", "CB0012"),
        ("item_ausente_desenho", "CJ1000", "AN0022"),
    },
    "CJ2000": {
        ("revisao_divergente", "—", "CJ2000"),
        ("quantidade_divergente", "CJ2000", "RT3552"),
        ("quantidade_divergente", "CJ2000", "OL220"),
        ("codigo_provavelmente_trocado", "SC2100", "EG2102"),
        ("item_ausente_desenho", "SC2100", "AN3500"),
    },
    "CJ3000": set(),
}


def gerar(destino: Path) -> None:
    pasta_des = destino / "desenhos"
    pasta_des.mkdir(parents=True, exist_ok=True)

    for codigo, linhas in DESENHOS.items():
        with open(pasta_des / f"{codigo}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(CABECALHO)
            w.writerows(linhas)

    with open(pasta_des / "_revisoes.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["codigo", "revisao"])
        w.writerows(REVISOES_DESENHO.items())

    with open(destino / "de_para_codigos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["codigo_desenho", "codigo_erp"])
        w.writerows(DE_PARA)

    db = destino / "erp_exemplo.db"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE produto (
            codigo    TEXT PRIMARY KEY,
            descricao TEXT NOT NULL,
            unidade   TEXT NOT NULL,
            revisao   TEXT,
            material  TEXT,
            tipo      TEXT NOT NULL  -- PA acabado | PI intermediário | MP | PC comprado | EMB | MC
        );
        CREATE TABLE estrutura (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            cod_pai    TEXT NOT NULL REFERENCES produto(codigo),
            cod_filho  TEXT NOT NULL REFERENCES produto(codigo),
            sequencia  TEXT,
            quantidade REAL NOT NULL,
            unidade    TEXT NOT NULL,
            perda_pct  REAL DEFAULT 0,
            dt_inicio  TEXT,
            dt_fim     TEXT
        );
        CREATE INDEX ix_estrutura_pai ON estrutura(cod_pai);
        """
    )
    con.executemany("INSERT INTO produto VALUES (?,?,?,?,?,?)", PRODUTOS)
    con.executemany(
        "INSERT INTO estrutura (cod_pai, cod_filho, sequencia, quantidade, unidade, dt_inicio, dt_fim) "
        "VALUES (?,?,?,?,?,?,?)",
        ESTRUTURA,
    )
    con.commit()
    con.close()
    print(f"Dados de exemplo gerados em {destino}")


if __name__ == "__main__":
    raiz = Path(__file__).resolve().parent.parent
    gerar(Path(sys.argv[1]) if len(sys.argv) > 1 else raiz / "dados" / "exemplo")
