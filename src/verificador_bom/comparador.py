"""Orquestra a verificação de um produto: carrega as duas BOMs, casa os itens,
roda as regras e monta o ResultadoVerificacao.

Internamente tudo é comparado pelo código *normalizado* (CH10203). Para quem
lê o relatório, cada divergência também guarda o código como está escrito na
fonte (CH-1020.3), em `codigo_exibicao`.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace

from .config import Config
from .fontes import FonteDesenho, FonteERP
from .modelos import (
    Divergencia,
    ItemBOM,
    LinhaComparativo,
    ResultadoVerificacao,
    Severidade,
    TipoDivergencia,
)
from .normalizacao import Normalizador
from .regras import REGISTRO, fmt_qtd, similaridade

Chave = tuple[str, str]  # (pai, componente), códigos normalizados

# Regras avaliadas quando o par pai/componente existe nas duas fontes
ORDEM_REGRAS_PAR = [
    TipoDivergencia.UNIDADE_DIVERGENTE,
    TipoDivergencia.QUANTIDADE_DIVERGENTE,
    TipoDivergencia.MATERIAL_DIVERGENTE,
    TipoDivergencia.REVISAO_DIVERGENTE,
    TipoDivergencia.DESCRICAO_DIVERGENTE,
]
ORDEM_SEVERIDADE = {s: i for i, s in enumerate(Severidade)}
SEM_PAI = "—"  # divergências do próprio conjunto (cabeçalho)


@dataclass
class _Execucao:
    """Estado de uma verificação. Uma instância por produto verificado."""

    produto: str
    exibicao: dict[str, str]
    divergencias: list[Divergencia] = field(default_factory=list)
    comparativo: list[LinhaComparativo] = field(default_factory=list)
    so_desenho: list[Divergencia] = field(default_factory=list)
    so_erp: list[Divergencia] = field(default_factory=list)
    itens_ok: int = 0
    _seq: int = 0

    def proximo_id(self) -> str:
        """ID provisório; o definitivo é dado após ordenar por severidade."""
        self._seq += 1
        return f"T{self._seq:03d}"

    def exibir(self, codigo: str) -> str:
        return self.exibicao.get(codigo, codigo)


class Verificador:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.norm = Normalizador(cfg)
        self.desenho = FonteDesenho(cfg, self.norm)
        self.erp = FonteERP(cfg, self.norm)

    def produtos(self, apenas_topo: bool = True) -> list[str]:
        """Conjuntos com desenho. Por padrão, omite subconjuntos que já são
        verificados dentro de um conjunto maior."""
        todos = self.desenho.conjuntos()
        if not apenas_topo:
            return todos
        filhos = {i.codigo for c in todos for i in self.desenho.carregar(c)}
        return [c for c in todos if c not in filhos]

    # ------------------------------------------------------------------ fluxo
    def verificar(self, produto: str) -> ResultadoVerificacao:
        produto = self.norm.codigo(produto)
        bom_d, bom_e, fora_vigencia = self._carregar(produto)
        ex = _Execucao(produto, self._mapa_exibicao(produto, bom_d, bom_e + list(fora_vigencia.values())))

        idx_d = self._indexar(bom_d, "desenho", ex)
        idx_e = self._indexar(bom_e, "ERP", ex)
        for chave in sorted(set(idx_d) | set(idx_e)):
            self._comparar_par(chave, idx_d.get(chave), idx_e.get(chave), fora_vigencia, ex)
        ex.divergencias += self._casar_trocados(ex)
        self._verificar_conjunto(ex, possui_estrutura=bool(bom_e or fora_vigencia))

        ex.divergencias.sort(key=lambda d: (ORDEM_SEVERIDADE[d.severidade], d.pai, d.codigo))
        for n, d in enumerate(ex.divergencias, 1):  # IDs na ordem de prioridade
            d.id = f"D{n:03d}"

        cad = self.erp.produto(produto) or {}
        return ResultadoVerificacao(
            produto=produto,
            produto_exibicao=ex.exibir(produto),
            descricao_produto=cad.get("descricao", ""),
            revisao_desenho=self.desenho.revisao(produto),
            revisao_erp=cad.get("revisao", ""),
            itens_desenho=len(idx_d),
            itens_erp=len(idx_e),
            itens_ok=ex.itens_ok,
            divergencias=ex.divergencias,
            comparativo=ex.comparativo,
        )

    # ------------------------------------------------------------ carga
    def _carregar(self, produto: str) -> tuple[list[ItemBOM], list[ItemBOM], dict[Chave, ItemBOM]]:
        """Devolve BOM do desenho, BOM vigente do ERP e componentes fora de vigência."""
        bom_d = self._filtrar(self.desenho.carregar(produto), erp=False)
        bom_e_total = self._filtrar(self.erp.carregar(produto), erp=True)
        if self.cfg.comparacao.limitar_profundidade_ao_desenho:
            pais_desenho = {i.pai for i in bom_d} | {produto}
            bom_e_total = [i for i in bom_e_total if i.pai in pais_desenho]

        bom_e = [i for i in bom_e_total if i.vigente]
        fora = {i.chave: i for i in bom_e_total if not i.vigente}
        if self.cfg.comparacao.modo == "explodido":
            bom_d = self._explodir(bom_d, produto)
            bom_e = self._explodir(bom_e, produto)
            fora = {(produto, i.codigo): i for i in fora.values()}
        return bom_d, bom_e, fora

    def _mapa_exibicao(self, produto: str, bom_d: list[ItemBOM], bom_e: list[ItemBOM]) -> dict[str, str]:
        """Código normalizado -> código como escrito na fonte (desenho tem prioridade)."""
        mapa = {i.codigo: i.codigo_original for i in bom_e if i.codigo_original}
        mapa.update({i.codigo: i.codigo_original for i in bom_d if i.codigo_original})
        mapa.update({c: self.desenho.nome_original(c) for c in self.desenho.conjuntos()})
        return mapa

    def _filtrar(self, itens: list[ItemBOM], erp: bool) -> list[ItemBOM]:
        ign_tipos = {t.upper() for t in self.cfg.comparacao.ignorar_tipos_erp}
        return [
            i for i in itens
            if not self.norm.ignorado(i.codigo) and not (erp and i.tipo in ign_tipos)
        ]

    def _indexar(self, itens: list[ItemBOM], origem: str, ex: _Execucao) -> dict[Chave, ItemBOM]:
        """Indexa por (pai, componente). Linhas repetidas são somadas e acusadas."""
        idx: dict[Chave, ItemBOM] = {}
        linhas: dict[Chave, int] = defaultdict(int)
        for i in itens:
            linhas[i.chave] += 1
            atual = idx.get(i.chave)
            idx[i.chave] = replace(atual, quantidade=atual.quantidade + i.quantidade) if atual else i
        for chave, n in linhas.items():
            if n > 1:
                valores = {"valor_desenho": f"{n} linhas"} if origem == "desenho" else {"valor_erp": f"{n} linhas"}
                self._registrar(
                    ex, ex.divergencias, TipoDivergencia.ITEM_DUPLICADO, chave,
                    f"Componente aparece {n} vezes sob o mesmo pai no {origem}; quantidades foram somadas.",
                    descricao=idx[chave].descricao, **valores,
                )
        return idx

    def _explodir(self, itens: list[ItemBOM], produto: str) -> list[ItemBOM]:
        """Quantidade total de cada componente por unidade do produto."""
        filhos: dict[str, list[ItemBOM]] = defaultdict(list)
        for i in itens:
            filhos[i.pai].append(i)
        totais: dict[str, ItemBOM] = {}

        def desce(pai: str, mult: float, visitados: frozenset[str]) -> None:
            for f in filhos.get(pai, []):
                q = f.quantidade * mult
                if f.codigo in totais:
                    totais[f.codigo].quantidade += q
                else:
                    totais[f.codigo] = replace(f, pai=produto, quantidade=q, nivel=1)
                if f.codigo not in visitados:
                    desce(f.codigo, q, visitados | {f.codigo})

        desce(produto, 1.0, frozenset({produto}))
        return list(totais.values())

    # ------------------------------------------------------------ comparação
    def _comparar_par(self, chave: Chave, d: ItemBOM | None, e: ItemBOM | None,
                      fora_vigencia: dict[Chave, ItemBOM], ex: _Execucao) -> None:
        cad = self.erp.produto(chave[1])
        if d and e:
            status = self._aplicar_regras(chave, d, e, cad, ex)
        elif d:
            status = "so_desenho"
            self._item_so_no_desenho(chave, d, cad, fora_vigencia.get(chave), ex)
        else:
            assert e is not None
            status = "so_erp"
            self._registrar(
                ex, ex.so_erp, TipoDivergencia.ITEM_AUSENTE_DESENHO, chave,
                "Item está na estrutura do ERP, mas não aparece na lista de materiais do desenho.",
                "", f"{fmt_qtd(e.quantidade)} {e.unidade}", descricao=e.descricao,
            )

        ex.comparativo.append(LinhaComparativo(
            pai=chave[0], codigo=chave[1],
            pai_exibicao=ex.exibir(chave[0]), codigo_exibicao=ex.exibir(chave[1]),
            descricao=(d.descricao if d else "") or (e.descricao if e else ""),
            qtd_desenho=d.quantidade if d else None, un_desenho=d.unidade if d else "",
            qtd_erp=e.quantidade if e else None, un_erp=e.unidade if e else "",
            rev_desenho=d.revisao if d else "",
            rev_erp=(cad or {}).get("revisao") or (e.revisao if e else ""),
            status=status,
        ))

    def _aplicar_regras(self, chave: Chave, d: ItemBOM, e: ItemBOM, cad: dict | None, ex: _Execucao) -> str:
        antes = len(ex.divergencias)
        for tipo in ORDEM_REGRAS_PAR:
            if not self.cfg.regra(tipo).ativa:
                continue
            achado = REGISTRO[tipo](d, e, cad, (self.cfg, self.norm))
            if achado:
                self._registrar(ex, ex.divergencias, achado.tipo, chave, achado.mensagem,
                                achado.valor_desenho, achado.valor_erp, descricao=d.descricao or e.descricao)
        if len(ex.divergencias) == antes:
            ex.itens_ok += 1
            return "ok"
        return "divergente"

    def _item_so_no_desenho(self, chave: Chave, d: ItemBOM, cad: dict | None,
                            fora_vigencia: ItemBOM | None, ex: _Execucao) -> None:
        qtd = f"{fmt_qtd(d.quantidade)} {d.unidade}"
        if fora_vigencia:
            self._registrar(
                ex, ex.divergencias, TipoDivergencia.ITEM_FORA_VIGENCIA, chave,
                "Componente existe na estrutura do ERP, mas com vigência encerrada ou futura na data de referência.",
                qtd, f"{fmt_qtd(fora_vigencia.quantidade)} {fora_vigencia.unidade} (fora de vigência)",
                descricao=d.descricao,
            )
        elif cad is None:
            self._registrar(
                ex, ex.so_desenho, TipoDivergencia.ITEM_SEM_CADASTRO, chave,
                f"O código {d.codigo_original} não existe no cadastro de produtos do ERP.",
                qtd, "", descricao=d.descricao,
            )
        else:
            self._registrar(
                ex, ex.so_desenho, TipoDivergencia.ITEM_AUSENTE_ERP, chave,
                "Item está no desenho e cadastrado no ERP, mas não está na estrutura deste pai.",
                qtd, "", descricao=d.descricao,
            )

    def _verificar_conjunto(self, ex: _Execucao, possui_estrutura: bool) -> None:
        """Divergências do cabeçalho: revisão do conjunto e cadastro do próprio produto."""
        chave = (SEM_PAI, ex.produto)
        rev_d = self.desenho.revisao(ex.produto)
        cad = self.erp.produto(ex.produto)
        rev_e = (cad or {}).get("revisao", "")
        if self.cfg.regra(TipoDivergencia.REVISAO_DIVERGENTE).ativa and rev_d and rev_e and rev_d != rev_e:
            self._registrar(ex, ex.divergencias, TipoDivergencia.REVISAO_DIVERGENTE, chave,
                            f"O conjunto está na revisão {rev_d} no desenho e {rev_e} no ERP.",
                            rev_d, rev_e, descricao=cad.get("descricao", "") if cad else "")
        if cad is None and not possui_estrutura:
            self._registrar(ex, ex.divergencias, TipoDivergencia.ITEM_SEM_CADASTRO, chave,
                            "O conjunto principal não tem cadastro nem estrutura no ERP.", rev_d, "")

    def _casar_trocados(self, ex: _Execucao) -> list[Divergencia]:
        """Junta 'só no desenho' + 'só no ERP' do mesmo pai com descrição parecida.

        É o erro mais comum na prática: o item certo foi trocado por um código
        parecido (outra bitola, outro fornecedor, revisão antiga com outro
        código). Em vez de duas divergências soltas, gera uma só, mais útil.
        """
        r = self.cfg.regra(TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO)
        if not r.ativa:
            return ex.so_desenho + ex.so_erp
        minimo = float(r.param("similaridade_minima", 80))
        candidatos = [
            (s, a, b)
            for a in ex.so_desenho for b in ex.so_erp
            if a.pai == b.pai and a.descricao and b.descricao
            and (s := similaridade(a.descricao, b.descricao)) >= minimo
        ]
        usados: set[str] = set()
        trocados: list[Divergencia] = []
        for s, a, b in sorted(candidatos, key=lambda t: -t[0]):
            if a.id in usados or b.id in usados:
                continue
            usados |= {a.id, b.id}
            self._registrar(
                ex, trocados, TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO, (a.pai, a.codigo),
                f"Desenho usa {a.codigo_exibicao} e ERP usa {b.codigo_exibicao} no mesmo pai, com descrições "
                f"{s:.0f}% parecidas: \"{a.descricao}\" x \"{b.descricao}\".",
                f"{a.codigo_exibicao} | {a.valor_desenho}", f"{b.codigo_exibicao} | {b.valor_erp}",
                descricao=a.descricao, relacionada_a=[b.codigo],
            )
        return trocados + [d for d in ex.so_desenho + ex.so_erp if d.id not in usados]

    # ------------------------------------------------------------ helpers
    def _registrar(self, ex: _Execucao, destino: list[Divergencia], tipo: TipoDivergencia, chave: Chave,
                   mensagem: str, valor_desenho: str = "", valor_erp: str = "", descricao: str = "",
                   relacionada_a: list[str] | None = None) -> None:
        """Cria a divergência (se a regra estiver ativa) e acrescenta em `destino`."""
        regra = self.cfg.regra(tipo)
        if not regra.ativa:
            return
        destino.append(Divergencia(
            id=ex.proximo_id(), tipo=tipo, severidade=regra.severidade, produto=ex.produto,
            pai=chave[0], codigo=chave[1],
            pai_exibicao=ex.exibir(chave[0]), codigo_exibicao=ex.exibir(chave[1]),
            mensagem=mensagem, valor_desenho=valor_desenho, valor_erp=valor_erp, descricao=descricao,
            relacionada_a=relacionada_a or [],
        ))
