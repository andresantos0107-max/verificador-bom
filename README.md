# 🔩 Verificador de Estrutura (BOM) · Desenho × ERP com IA

![Python](https://img.shields.io/badge/python-3.10%2B-1f4e79)
![Testes](https://img.shields.io/badge/testes-pytest-067647)
![IA](https://img.shields.io/badge/IA-Claude%20(Anthropic)-c4320a)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-475467)

> Protótipo de portfólio **PCP com IA**. Compara a lista de materiais do **desenho** (CAD/PDM) com a **estrutura de produto cadastrada no ERP**, aponta cada divergência com severidade e usa IA para explicar a causa provável e o que fazer, antes que o erro vire compra errada, falta na linha ou retrabalho.

![Relatório HTML gerado pelo verificador](docs/img/relatorio_html.png)

---

## O problema

Em toda indústria que fabrica sob projeto, a mesma estrutura vive em dois lugares: no **desenho**, mantido pela Engenharia, e no **ERP**, de onde o MRP calcula compras, ordens de produção e requisições. Quando os dois se desalinham:

| Divergência | O que acontece no chão de fábrica |
|---|---|
| Item no desenho e fora do ERP | O MRP não compra, a montagem para por falta |
| Item no ERP e fora do desenho | Compra e estoque de item que ninguém usa |
| Quantidade diferente | Falta ou sobra, custo padrão errado |
| Código trocado (M10 × M12) | Separa e monta a peça errada |
| Revisão diferente | Produz pela revisão antiga |
| Material diferente | Compra ou corta o material errado |

A conferência costuma ser manual, linha a linha, em planilha. Este projeto automatiza essa conferência e prioriza o que precisa de ação.

## O que ele faz

1. **Lê as duas fontes**: exports do PDM (CSV/XLSX, qualquer layout, mapeado no YAML) e o banco SQL do ERP (consulta configurável, com exemplo para TOTVS Protheus).
2. **Normaliza** códigos (`CH-1020.3` = `CH10203`), unidades (`PÇ` = `UN` = `PC`, `1200 MM` = `1,2 M`), revisões (`REV. 02` = `2`) e aplica tabela **de-para** de códigos.
3. **Compara** por nível (cada par pai/componente) ou **explodido** (quantidade total por produto), respeitando a **vigência** dos componentes no ERP.
4. **Roda 11 regras** parametrizáveis, cada uma com severidade e tolerância próprias.
5. **Analisa com IA**: o Claude recebe as divergências do produto inteiro, identifica padrões, sugere causa e ação por divergência e escreve um resumo executivo para decidir se a OP pode ser liberada. Sem credencial, uma heurística local faz o mesmo papel, sem custo.
6. **Gera relatórios**: HTML para leitura, Excel com colunas de tratativa (responsável/status) e JSON para integração. Também há um **painel Streamlit**.

## Como funciona

```mermaid
flowchart LR
    subgraph Fontes
      A[Desenhos<br/>CSV / XLSX do PDM]
      B[(ERP<br/>SQL)]
    end
    A --> N[Normalização<br/>códigos · unidades · revisões · de-para]
    B --> N
    N --> C[Comparador<br/>por nível ou explodido<br/>+ vigência]
    C --> R[Motor de regras<br/>11 regras parametrizáveis]
    R --> H[Heurística local<br/>causa e ação padrão]
    H --> IA{{Claude<br/>análise de contexto}}
    IA --> O[Relatórios<br/>HTML · Excel · JSON]
    IA --> P[Painel Streamlit]
    Y[/parametros.yaml/] -.-> N & C & R & IA
```

O motor de regras é **determinístico**: encontra *o que* está diferente, sempre da mesma forma, e é coberto por testes contra um gabarito. A IA entra depois, para o que regra fixa não faz bem: olhar o conjunto e dizer *por que* provavelmente aconteceu ("as três divergências estão no subconjunto que mudou da revisão B para C: provável ECN não implementada no ERP"). A resposta do modelo vem em **JSON validado por schema**, então o relatório nunca depende de interpretar texto livre.

## Regras de verificação

| Regra | Severidade padrão | Parâmetros |
|---|---|---|
| Item do desenho ausente no ERP | Crítica | |
| Código sem cadastro no ERP | Crítica | |
| Código provavelmente trocado | Crítica | similaridade mínima da descrição |
| Item do ERP ausente no desenho | Alta | tipos de item ignorados (embalagem, consumível...) |
| Componente fora de vigência | Alta | data de referência |
| Quantidade divergente | Alta | tolerância relativa e absoluta |
| Material divergente | Alta | |
| Unidade divergente | Média | sinônimos e fatores de conversão |
| Revisão divergente | Média | |
| Componente duplicado | Média | |
| Descrição divergente | Baixa | similaridade mínima (fuzzy) |

O status do produto vem da pior severidade: **BLOQUEADO** (alguma crítica), **ATENÇÃO** (alguma alta), **LIBERADO COM RESSALVAS** ou **LIBERADO**. Na CLI, o código de saída é `2` quando há produto bloqueado, o que permite usar o verificador como etapa automática antes da liberação de OPs.

## Começando

```bash
git clone https://github.com/<seu-usuario>/verificador-bom.git
cd verificador-bom
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[painel,dev]"

verificador-bom verificar --sem-ia          # roda com os dados de exemplo
streamlit run app/painel.py                 # painel interativo
pytest                                      # testes
```

Outros comandos:

```bash
verificador-bom verificar -p CJ-1000 -p CJ-2000     # só alguns conjuntos
verificador-bom verificar --modo explodido          # compara quantidades totais
verificador-bom produtos                            # lista os conjuntos com desenho
verificador-bom gerar-exemplo                       # recria a massa de dados fictícia
```

### Ativando a análise com IA

A análise usa a API da Anthropic (modelo `claude-opus-5-5` por padrão, configurável). Configure uma credencial de uma destas formas:

```bash
ant auth login                       # login pelo navegador (Claude Console)
# ou
export ANTHROPIC_API_KEY="sk-ant-..."
```

Com `ia.modo: auto` (padrão), o verificador usa o Claude se houver credencial e cai para a heurística local se não houver. Só um resumo das divergências é enviado (códigos, descrições e quantidades), nunca o banco inteiro; o limite fica em `ia.max_divergencias_enviadas`.

## Parametrização

Tudo que muda de uma empresa para outra fica em [`config/parametros.yaml`](config/parametros.yaml), comentado seção a seção. Os pontos principais:

```yaml
desenho:
  pasta: "dados/exemplo/desenhos"
  colunas:                 # layout do export do seu PDM
    item: "ITEM"           # 1, 1.1, 1.1.2 -> define a hierarquia
    codigo: "Nº DA PEÇA"
    quantidade: "QTD."

erp:
  conexao: "sqlite:///dados/exemplo/erp_exemplo.db"   # ou mssql+pyodbc://...${ERP_SENHA}...
  consulta_estrutura: |    # qualquer SQL que devolva pai, filho, quantidade, unidade...

normalizacao:
  codigo: {remover_caracteres: "[-./ ]"}
  conversoes_unidade: [{de: MM, para: M, fator: 0.001}]

regras:
  quantidade_divergente: {severidade: alta, tolerancia_relativa: 0.02}
  descricao_divergente:  {ativa: false}               # liga/desliga
```

Detalhes de cada chave em [`docs/parametrizacao.md`](docs/parametrizacao.md). Para conectar a um ERP real, veja a seção correspondente nesse mesmo documento (há uma consulta pronta para **TOTVS Protheus**, tabelas SG1/SB1).

## Dados de exemplo

Os dados em `dados/exemplo/` são **fictícios** e foram montados para cobrir todas as regras:

| Conjunto | Cenário | Resultado esperado |
|---|---|---|
| `CJ-1000` Suporte do motor | 11 divergências plantadas, uma de cada tipo | BLOQUEADO |
| `CJ-2000` Redutor RD-40 | subconjunto em arquivo próprio, coroa Z=56 trocada por Z=58, revisão do conjunto desatualizada | BLOQUEADO |
| `CJ-3000` Tampa de inspeção | estrutura correta (caso de controle) | LIBERADO |

O gabarito fica em [`scripts/gerar_dados_exemplo.py`](scripts/gerar_dados_exemplo.py) e os testes garantem que o verificador encontra **exatamente** essas divergências, nem mais nem menos. Veja o [relatório de exemplo](docs/exemplo/relatorio_exemplo.html) e a [planilha de exemplo](docs/exemplo/relatorio_exemplo.xlsx).

## Estrutura do projeto

```
verificador-bom/
├── config/parametros.yaml        # toda a parametrização
├── src/verificador_bom/
│   ├── fontes/                   # leitura do desenho (CSV/XLSX) e do ERP (SQL)
│   ├── normalizacao.py           # códigos, unidades, revisões, de-para
│   ├── comparador.py             # casamento de itens, vigência, modo explodido
│   ├── regras.py                 # regras independentes, registradas por decorator
│   ├── ia/                       # heurística local + análise com Claude
│   ├── relatorios/               # HTML (Jinja2), Excel (openpyxl), JSON
│   └── cli.py                    # linha de comando
├── app/painel.py                 # painel Streamlit
├── scripts/gerar_dados_exemplo.py
├── tests/                        # pytest, incluindo a IA com cliente falso
└── docs/                         # arquitetura, parametrização, exemplos
```

## Próximos passos

- [ ] Leitura direta do PDM (API do SolidWorks PDM / Autodesk Vault) em vez de export
- [ ] Histórico de verificações para medir a aderência ao longo do tempo
- [ ] Gerar a proposta de correção da estrutura (arquivo de carga para o ERP) a partir das divergências aprovadas
- [ ] Leitura da BOM direto do PDF do desenho com visão computacional

## Autor

**André Buhler**, PCP e S&OP. Projeto do portfólio *PCP com IA*.

Licença MIT. Os dados deste repositório são fictícios.
