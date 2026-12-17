"""Orquestra a verificação de um produto: carrega as duas BOMs, casa os itens,
roda as regras e monta o ResultadoVerificacao."""

from __future__ import annotations

from collections import defaultdict

from .config import Config
from .fontes import FonteDesenho, FonteERP
from .modelos import (
    Divergencia,
    ItemBOM,
    LinhaComparativo,
    ResultadoVerificacao,
    TipoDivergencia,
)
from .normalizacao import Normalizador
from .regras import REGISTRO, fmt_qtd, similaridade

# Ordem em que as regras de par são avaliadas (afeta só a ordem no relatório)
ORDEM_REGRAS_PAR = [
    TipoDivergencia.UNIDADE_DIVERGENTE,
    TipoDivergencia.QUANTIDADE_DIVERGENTE,
    TipoDivergencia.MATERIAL_DIVERGENTE,
    TipoDivergencia.REVISAO_DIVERGENTE,
    TipoDivergencia.DESCRICAO_DIVERGENTE,
]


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

    # ------------------------------------------------------------------
    def verificar(self, produto: str) -> ResultadoVerificacao:
        produto = self.norm.codigo(produto)
        self._seq = 0
        self._produto = produto
        divs: list[Divergencia] = []

        bom_d = self._filtrar(self.desenho.carregar(produto), erp=False)
        bom_e_total = self._filtrar(self.erp.carregar(produto), erp=True)
        if self.cfg.comparacao.limitar_profundidade_ao_desenho:
            pais_desenho = {i.pai for i in bom_d} | {produto}
            bom_e_total = [i for i in bom_e_total if i.pai in pais_desenho]
        bom_e = [i for i in bom_e_total if i.vigente]
        fora_vig = {i.chave: i for i in bom_e_total if not i.vigente}

        if self.cfg.comparacao.modo == "explodido":
            bom_d = self._explodir(bom_d, produto)
            bom_e = self._explodir(bom_e, produto)
            fora_vig = {(produto, i.codigo): i for i in fora_vig.values()}

        idx_d, dup_d = self._indexar(bom_d)
        idx_e, dup_e = self._indexar(bom_e)
        for origem, dups in (("desenho", dup_d), ("ERP", dup_e)):
            for chave, n in dups.items():
                divs += self._nova(
                    TipoDivergencia.ITEM_DUPLICADO, chave,
                    f"Componente aparece {n} vezes sob o mesmo pai no {origem}; quantidades foram somadas.",
                    descricao=(idx_d.get(chave) or idx_e.get(chave)).descricao,
                    **({"valor_desenho": f"{n} linhas"} if origem == "desenho" else {"valor_erp": f"{n} linhas"}),
                )

        comparativo: list[LinhaComparativo] = []
        so_desenho: list[Divergencia] = []
        so_erp: list[Divergencia] = []
        itens_ok = 0

        for chave in sorted(set(idx_d) | set(idx_e)):
            d, e = idx_d.get(chave), idx_e.get(chave)
            cad = self.erp.produto(chave[1])
            if d and e:
                achados = []
                for tipo in ORDEM_REGRAS_PAR:
                    if self.cfg.regra(tipo).ativa:
                        a = REGISTRO[tipo](d, e, cad, (self.cfg, self.norm))
                        if a:
                            achados += self._nova(a.tipo, chave, a.mensagem, a.valor_desenho, a.valor_erp,
                                                  descricao=d.descricao or e.descricao)
                divs += achados
                itens_ok += not achados
                status = "divergente" if achados else "ok"
            elif d:
                if chave in fora_vig:
                    fv = fora_vig[chave]
                    novas = self._nova(
                        TipoDivergencia.ITEM_FORA_VIGENCIA, chave,
                        "Componente existe na estrutura do ERP, mas com vigência encerrada ou futura "
                        "na data de referência.",
                        f"{fmt_qtd(d.quantidade)} {d.unidade}", f"{fmt_qtd(fv.quantidade)} {fv.unidade} (fora de vigência)",
                        descricao=d.descricao,
                    )
                    divs += novas
                elif cad is None:
                    so_desenho += self._nova(
                        TipoDivergencia.ITEM_SEM_CADASTRO, chave,
                        f"O código {d.codigo_original} não existe no cadastro de produtos do ERP.",
                        f"{fmt_qtd(d.quantidade)} {d.unidade}", "", descricao=d.descricao,
                    )
                else:
                    so_desenho += self._nova(
                        TipoDivergencia.ITEM_AUSENTE_ERP, chave,
                        "Item está no desenho e cadastrado no ERP, mas não está na estrutura deste pai.",
                        f"{fmt_qtd(d.quantidade)} {d.unidade}", "", descricao=d.descricao,
                    )
                status = "so_desenho"
            else:
                so_erp += self._nova(
                    TipoDivergencia.ITEM_AUSENTE_DESENHO, chave,
                    "Item está na estrutura do ERP, mas não aparece na lista de materiais do desenho.",
                    "", f"{fmt_qtd(e.quantidade)} {e.unidade}", descricao=e.descricao,
                )
                status = "so_erp"

            comparativo.append(LinhaComparativo(
                pai=chave[0], codigo=chave[1],
                descricao=(d.descricao if d else "") or (e.descricao if e else ""),
                qtd_desenho=d.quantidade if d else None, un_desenho=d.unidade if d else "",
                qtd_erp=e.quantidade if e else None, un_erp=e.unidade if e else "",
                rev_desenho=d.revisao if d else "",
                rev_erp=(cad or {}).get("revisao") or (e.revisao if e else ""),
                status=status,
            ))

        divs += self._casar_trocados(so_desenho, so_erp)

        # Revisão do conjunto principal (cabeçalho do desenho x cadastro)
        rev_d = self.desenho.revisao(produto)
        cad_prod = self.erp.produto(produto) or {}
        rev_e = cad_prod.get("revisao", "")
        if self.cfg.regra(TipoDivergencia.REVISAO_DIVERGENTE).ativa and rev_d and rev_e and rev_d != rev_e:
            divs[:0] = self._nova(
                TipoDivergencia.REVISAO_DIVERGENTE, ("—", produto),
                f"O conjunto está na revisão {rev_d} no desenho e {rev_e} no ERP.",
                rev_d, rev_e, descricao=cad_prod.get("descricao", ""),
            )
        if not cad_prod and not bom_e_total:
            divs[:0] = self._nova(
                TipoDivergencia.ITEM_SEM_CADASTRO, ("—", produto),
                "O conjunto principal não tem cadastro nem estrutura no ERP.", rev_d, "",
            )

        ordem = {s: i for i, s in enumerate(["critica", "alta", "media", "baixa", "info"])}
        divs.sort(key=lambda x: (ordem[x.severidade.value], x.pai, x.codigo))
        for n, d in enumerate(divs, 1):  # IDs na ordem de prioridade
            d.id = f"D{n:03d}"

        return ResultadoVerificacao(
            produto=produto,
            descricao_produto=cad_prod.get("descricao", ""),
            revisao_desenho=rev_d,
            revisao_erp=rev_e,
            itens_desenho=len(idx_d),
            itens_erp=len(idx_e),
            itens_ok=itens_ok,
            divergencias=divs,
            comparativo=comparativo,
        )

    # ------------------------------------------------------------ helpers
    def _nova(self, tipo, chave, mensagem, valor_desenho="", valor_erp="", descricao="") -> list[Divergencia]:
        r = self.cfg.regra(tipo)
        if not r.ativa:
            return []
        self._seq += 1
        return [Divergencia(
            id=f"D{self._seq:03d}", tipo=tipo, severidade=r.severidade, produto=self._produto,
            pai=chave[0], codigo=chave[1], mensagem=mensagem,
            valor_desenho=valor_desenho, valor_erp=valor_erp, descricao=descricao,
        )]

    def _filtrar(self, itens: list[ItemBOM], erp: bool) -> list[ItemBOM]:
        ign_tipos = {t.upper() for t in self.cfg.comparacao.ignorar_tipos_erp}
        saida = []
        for i in itens:
            if self.norm.ignorado(i.codigo):
                continue
            if erp and i.tipo in ign_tipos:
                continue
            saida.append(i)
        return saida

    @staticmethod
    def _indexar(itens: list[ItemBOM]) -> tuple[dict, dict]:
        idx: dict[tuple, ItemBOM] = {}
        cont: dict[tuple, int] = defaultdict(int)
        for i in itens:
            cont[i.chave] += 1
            if i.chave in idx:
                atual = idx[i.chave]
                idx[i.chave] = ItemBOM(**{**atual.__dict__, "quantidade": atual.quantidade + i.quantidade})
            else:
                idx[i.chave] = i
        return idx, {k: n for k, n in cont.items() if n > 1}

    def _explodir(self, itens: list[ItemBOM], produto: str) -> list[ItemBOM]:
        """Quantidade total de cada componente por unidade do produto."""
        filhos = defaultdict(list)
        for i in itens:
            filhos[i.pai].append(i)
        totais: dict[str, ItemBOM] = {}

        def desce(pai: str, mult: float, visit: frozenset):
            for f in filhos.get(pai, []):
                q = f.quantidade * mult
                if f.codigo in totais:
                    totais[f.codigo].quantidade += q
                else:
                    totais[f.codigo] = ItemBOM(**{**f.__dict__, "pai": produto, "quantidade": q, "nivel": 1})
                if f.codigo not in visit:
                    desce(f.codigo, q, visit | {f.codigo})

        desce(produto, 1.0, frozenset({produto}))
        return list(totais.values())

    def _casar_trocados(self, so_desenho: list[Divergencia], so_erp: list[Divergencia]) -> list[Divergencia]:
        """Junta 'só no desenho' + 'só no ERP' do mesmo pai com descrição parecida.

        É o erro mais comum na prática: o item certo foi trocado por um código
        parecido (outra bitola, outro fornecedor, revisão antiga com outro
        código). Em vez de duas divergências soltas, gera uma só, mais útil.
        """
        r = self.cfg.regra(TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO)
        if not r.ativa:
            return so_desenho + so_erp
        minimo = float(r.param("similaridade_minima", 80))
        candidatos = []
        for a in so_desenho:
            for b in so_erp:
                if a.pai == b.pai and a.descricao and b.descricao:
                    s = similaridade(a.descricao, b.descricao)
                    if s >= minimo:
                        candidatos.append((s, a, b))
        usados: set[str] = set()
        saida: list[Divergencia] = []
        for s, a, b in sorted(candidatos, key=lambda t: -t[0]):
            if a.id in usados or b.id in usados:
                continue
            usados |= {a.id, b.id}
            saida += self._nova(
                TipoDivergencia.CODIGO_PROVAVELMENTE_TROCADO, (a.pai, a.codigo),
                f"Desenho usa {a.codigo} e ERP usa {b.codigo} no mesmo pai, com descrições "
                f"{s:.0f}% parecidas: \"{a.descricao}\" x \"{b.descricao}\".",
                f"{a.codigo} | {a.valor_desenho}", f"{b.codigo} | {b.valor_erp}", descricao=a.descricao,
            )
            saida[-1].relacionada_a = [b.codigo]
        saida += [d for d in so_desenho + so_erp if d.id not in usados]
        return saida
