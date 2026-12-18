"""Modelos de dados do verificador.

Tudo que circula entre as camadas (fontes -> comparador -> IA -> relatórios)
passa por estas estruturas, o que mantém cada camada independente.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum


class Origem(str, Enum):
    DESENHO = "desenho"
    ERP = "erp"


class Severidade(str, Enum):
    CRITICA = "critica"
    ALTA = "alta"
    MEDIA = "media"
    BAIXA = "baixa"
    INFO = "info"

    @property
    def peso(self) -> int:
        return {"critica": 5, "alta": 3, "media": 2, "baixa": 1, "info": 0}[self.value]

    @property
    def rotulo(self) -> str:
        return {
            "critica": "Crítica",
            "alta": "Alta",
            "media": "Média",
            "baixa": "Baixa",
            "info": "Info",
        }[self.value]


class TipoDivergencia(str, Enum):
    ITEM_AUSENTE_ERP = "item_ausente_erp"
    ITEM_AUSENTE_DESENHO = "item_ausente_desenho"
    ITEM_SEM_CADASTRO = "item_sem_cadastro"
    ITEM_FORA_VIGENCIA = "item_fora_vigencia"
    QUANTIDADE_DIVERGENTE = "quantidade_divergente"
    UNIDADE_DIVERGENTE = "unidade_divergente"
    REVISAO_DIVERGENTE = "revisao_divergente"
    DESCRICAO_DIVERGENTE = "descricao_divergente"
    MATERIAL_DIVERGENTE = "material_divergente"
    ITEM_DUPLICADO = "item_duplicado"
    CODIGO_PROVAVELMENTE_TROCADO = "codigo_provavelmente_trocado"

    @property
    def rotulo(self) -> str:
        return ROTULOS_TIPO[self]


ROTULOS_TIPO = {
    TipoDivergencia.ITEM_AUSENTE_ERP: "Item do desenho ausente no ERP",
    TipoDivergencia.ITEM_AUSENTE_DESENHO: "Item do ERP ausente no desenho",
    TipoDivergencia.ITEM_SEM_CADASTRO: "Código sem cadastro no ERP",
    TipoDivergencia.ITEM_FORA_VIGENCIA: "Componente fora de vigência no ERP",
    TipoDivergencia.QUANTIDADE_DIVERGENTE: "Quantidade divergente",
    TipoDivergencia.UNIDADE_DIVERGENTE: "Unidade de medida divergente",
    TipoDivergencia.REVISAO_DIVERGENTE: "Revisão divergente",
    TipoDivergencia.DESCRICAO_DIVERGENTE: "Descrição divergente",
    TipoDivergencia.MATERIAL_DIVERGENTE: "Material divergente",
    TipoDivergencia.ITEM_DUPLICADO: "Componente duplicado na estrutura",
    TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO: "Código provavelmente trocado",
}


@dataclass
class ItemBOM:
    """Uma linha de estrutura: um componente (filho) dentro de um pai."""

    pai: str
    codigo: str
    quantidade: float
    unidade: str = "UN"
    descricao: str = ""
    revisao: str = ""
    material: str = ""
    tipo: str = ""
    sequencia: str = ""
    nivel: int = 1
    vigente: bool = True
    origem: Origem = Origem.DESENHO
    codigo_original: str = ""  # código como veio da fonte, antes da normalização

    @property
    def chave(self) -> tuple[str, str]:
        return (self.pai, self.codigo)


@dataclass
class Divergencia:
    id: str
    tipo: TipoDivergencia
    severidade: Severidade
    produto: str
    pai: str
    codigo: str
    mensagem: str
    pai_exibicao: str = ""      # código como escrito na fonte (ex.: CH-1020.3)
    codigo_exibicao: str = ""
    valor_desenho: str = ""
    valor_erp: str = ""
    descricao: str = ""
    # Preenchidos pela camada de análise (heurística ou IA)
    causa_provavel: str = ""
    acao_recomendada: str = ""
    confianca: str = ""
    relacionada_a: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tipo"] = self.tipo.value
        d["tipo_rotulo"] = self.tipo.rotulo
        d["severidade"] = self.severidade.value
        d["severidade_rotulo"] = self.severidade.rotulo
        return d


@dataclass
class LinhaComparativo:
    """Visão lado a lado de um par pai/componente nas duas fontes."""

    pai: str
    codigo: str
    pai_exibicao: str
    codigo_exibicao: str
    descricao: str
    qtd_desenho: float | None
    un_desenho: str
    qtd_erp: float | None
    un_erp: str
    rev_desenho: str
    rev_erp: str
    status: str  # "ok" | "divergente" | "so_desenho" | "so_erp"


@dataclass
class AnaliseIA:
    modo: str  # "claude" | "heuristica"
    resumo_executivo: str
    prioridades: list[str] = field(default_factory=list)
    observacoes: list[str] = field(default_factory=list)
    modelo: str = ""


@dataclass
class ResultadoVerificacao:
    produto: str
    produto_exibicao: str
    descricao_produto: str
    revisao_desenho: str
    revisao_erp: str
    itens_desenho: int
    itens_erp: int
    itens_ok: int
    divergencias: list[Divergencia]
    comparativo: list[LinhaComparativo]
    gerado_em: datetime = field(default_factory=datetime.now)
    analise: AnaliseIA | None = None

    @property
    def total_pares(self) -> int:
        return len(self.comparativo)

    @property
    def aderencia(self) -> float:
        """% de pares pai/componente idênticos nas duas fontes."""
        if not self.comparativo:
            return 100.0
        return round(100.0 * self.itens_ok / len(self.comparativo), 1)

    @property
    def indice_risco(self) -> int:
        return sum(d.severidade.peso for d in self.divergencias)

    def contagem_por_severidade(self) -> dict[str, int]:
        cont = {s.value: 0 for s in Severidade}
        for d in self.divergencias:
            cont[d.severidade.value] += 1
        return cont

    def contagem_por_tipo(self) -> dict[str, int]:
        cont: dict[str, int] = {}
        for d in self.divergencias:
            cont[d.tipo.rotulo] = cont.get(d.tipo.rotulo, 0) + 1
        return dict(sorted(cont.items(), key=lambda kv: -kv[1]))

    @property
    def status_geral(self) -> str:
        sev = self.contagem_por_severidade()
        if sev["critica"]:
            return "BLOQUEADO"
        if sev["alta"]:
            return "ATENÇÃO"
        if self.divergencias:
            return "LIBERADO COM RESSALVAS"
        return "LIBERADO"
