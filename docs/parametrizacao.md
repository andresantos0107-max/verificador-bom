# Parametrização

Todo o comportamento do verificador vem de `config/parametros.yaml`. O arquivo é validado na inicialização: uma chave escrita errado gera erro claro em vez de ser ignorada.

Caminhos relativos são resolvidos a partir da raiz do projeto (a pasta acima de `config/`).

## `desenho`

| Chave | Descrição |
|---|---|
| `pasta` | Pasta com um arquivo por conjunto. O nome do arquivo é o código do conjunto. Arquivos que começam com `_` são ignorados. |
| `separador_csv`, `decimal_csv`, `encoding` | Formato do CSV exportado. |
| `colunas` | De-para entre o cabeçalho do arquivo e o campo interno. Obrigatórios: `codigo` e `quantidade`. |
| `colunas.item` | Numeração indentada (`1`, `1.1`, `1.1.2`). O pai de `1.1.2` é o componente da linha `1.1`. |
| `colunas.pai` | Alternativa a `item`, quando o export já traz o pai de cada linha. |
| `arquivo_revisoes` | CSV `codigo;revisao` com a revisão de cada desenho de conjunto. |

Se um componente tiver arquivo próprio na pasta (subconjunto desenhado à parte), ele é expandido automaticamente. Nesse caso, a CLI verifica só os conjuntos de topo, e o subconjunto entra dentro do conjunto pai.

## `erp`

| Chave | Descrição |
|---|---|
| `conexao` | `sqlite:///arquivo.db` ou URL SQLAlchemy. `${VAR}` é lido do ambiente. |
| `consulta_estrutura` | SQL que devolve `pai, filho, quantidade, unidade` e, opcionalmente, `sequencia, inicio, fim, descricao, revisao, material, tipo`. |
| `consulta_produtos` | SQL do cadastro: `codigo, descricao, unidade, revisao, material, tipo`. |

### Conectando a um ERP real

1. Instale o extra SQL e o driver do banco: `pip install ".[sql]" pyodbc`.
2. Use uma URL SQLAlchemy com a senha em variável de ambiente:
   ```yaml
   conexao: "mssql+pyodbc://leitura:${ERP_SENHA}@srv-erp/PROTHEUS?driver=ODBC+Driver+18+for+SQL+Server"
   ```
3. Use um usuário **somente leitura**. O verificador só executa `SELECT`.
4. Ajuste as consultas. Exemplo para TOTVS Protheus:
   ```sql
   SELECT G1_COD AS pai, G1_COMP AS filho, G1_TRT AS sequencia,
          G1_QUANT AS quantidade, B1_UM AS unidade,
          G1_INI AS inicio, G1_FIM AS fim,
          B1_DESC AS descricao, B1_REVATU AS revisao, B1_TIPO AS tipo, '' AS material
     FROM SG1010 G1
     JOIN SB1010 B1 ON B1_COD = G1_COMP AND B1.D_E_L_E_T_ = ' '
    WHERE G1.D_E_L_E_T_ = ' ' AND G1_FILIAL = '01'
   ```
   Datas no formato `AAAAMMDD` são reconhecidas.

## `normalizacao`

| Chave | Descrição |
|---|---|
| `codigo.maiusculas`, `codigo.remover_espacos` | Padronização básica. |
| `codigo.remover_caracteres` | Regex de caracteres removidos antes de comparar. |
| `codigo.remover_zeros_esquerda` | `000123` = `123`. |
| `arquivo_de_para` | CSV `codigo_desenho;codigo_erp`, aplicado aos códigos do desenho. |
| `unidades_sinonimos` | Unidade padrão e seus sinônimos. |
| `conversoes_unidade` | Fatores aceitos antes de acusar divergência (`1200 MM` = `1,2 M`). |

## `comparacao`

| Chave | Descrição |
|---|---|
| `modo` | `por_nivel`: compara cada par pai/componente. `explodido`: soma a quantidade total de cada item no produto. |
| `data_referencia` | Data usada para a vigência (`null` = hoje). |
| `limitar_profundidade_ao_desenho` | Ignora níveis do ERP que o desenho não detalha (ex.: matéria-prima de uma peça fabricada). |
| `ignorar_tipos_erp` | Tipos de produto do ERP que não aparecem em desenho (embalagem, consumível, mão de obra). |
| `ignorar_codigos` | Regex de códigos ignorados nas duas fontes (linhas de referência, notas). |

## `regras`

Cada regra aceita `ativa` e `severidade` (`critica`, `alta`, `media`, `baixa`, `info`), além de parâmetros próprios:

| Regra | Parâmetros extras |
|---|---|
| `quantidade_divergente` | `tolerancia_relativa` (fração), `tolerancia_absoluta` |
| `descricao_divergente` | `similaridade_minima` (0 a 100) |
| `codigo_provavelmente_trocado` | `similaridade_minima` (0 a 100) |

Para criar uma regra nova, escreva a função em `src/verificador_bom/regras.py`, registre com `@regra(TipoDivergencia.X)` e adicione o tipo em `modelos.py`.

## `ia`

| Chave | Descrição |
|---|---|
| `modo` | `auto` (Claude se houver credencial), `claude` (falha sem credencial) ou `heuristica`. |
| `modelo` | Modelo da Anthropic. Padrão `claude-opus-5-5`. |
| `esforco` | Profundidade de raciocínio: `low`, `medium`, `high`. |
| `max_divergencias_enviadas` | Limite de divergências enviadas por produto. |

## `saida`

| Chave | Descrição |
|---|---|
| `pasta` | Onde os relatórios são gravados. |
| `formatos` | Qualquer combinação de `html`, `xlsx`, `json`. |
