# Protocolo de limpeza das atas (fase 2)

Este protocolo vale para as atas do Copom em inglês e serve de modelo para os outros sete bancos.
Ele prepara o texto para três usos: tom hawkish/dovish, sentimento e incerteza, e medidas textuais
(legibilidade, tópicos e inovação). O código está em `limpar_atas.py`.

## Princípios tirados da literatura

1. **A unidade de análise é a sentença, com o documento ao lado.** Os principais trabalhos de
   classificação hawkish/dovish anotam e classificam sentenças e depois agregam por documento.
   É o caso de Shah et al. (2023), com as atas do FOMC, e de Santos (2026), com o Copom. Por isso
   a saída tem três níveis ligados por identificadores: documento, parágrafo e sentença.
2. **Há duas camadas de texto.** Os modelos transformer (FinBERT, RoBERTa, LLMs) precisam da frase
   inteira, com negação, modais e números. Já os dicionários (Loughran–McDonald, léxicos
   hawkish-dovish) e os modelos de tópicos usam tokens normalizados. Kim et al. (2024) removem
   stopwords antes do modelo. Aqui, a remoção acontece só na camada de tokens, e palavras como
   "not", "no", "may", "could" e "should" ficam, porque carregam tom e incerteza.
3. **Os erros de segmentação contaminam o tom.** Santos (2026) mostra que frases coladas
   ("rates.The") juntam sinais hawkish e dovish numa única sentença. Por isso o código separa
   pontos colados, protege abreviações e decimais ("U.S.", "p.a.", "13.75%") e marca, sem apagar,
   as sentenças com menos de 4 palavras.
4. **A seção da ata é uma variável, não ruído.** Shah et al. (2023) classificam como neutra a
   sentença que não trata da orientação da política. Por isso cada sentença leva a sua seção e um
   indicador `secao_politica`, que marca as partes "Discussion about the conduct of monetary
   policy" e "Monetary policy decision". Assim dá para medir o tom só nessas partes ou na ata
   inteira.
5. **Tudo é auditável.** Baird (2024) mostra que métodos diferentes de sentimento dão resultados
   diferentes no mesmo texto e defende uma limpeza reproduzível. Por isso o texto bruto continua
   intacto em `dados/brutos`, cada regra fica no código e o relatório de qualidade lista as atas
   que precisam ser conferidas à mão.

## Passo a passo

| # | Etapa | O que faz | Por quê |
|---|---|---|---|
| 1 | Escolha da fonte | Usa o HTML quando ele tem pelo menos 2.000 caracteres e o PDF nos outros casos | As reuniões 200 a 231 vêm da API sem texto |
| 2 | Extração do HTML | Separa os blocos por parágrafo, título e item; descarta tabelas, scripts e chamadas de nota | Tabelas são números, não discurso |
| 3 | Extração do PDF | Remove cabeçalhos e rodapés repetidos e números de página, desfaz hifenização e junta parágrafos partidos na virada de página | O PDF quebra o texto em linhas |
| 4 | Normalização | Aplica Unicode NFKC, aspas e travessões simples, espaços únicos e remove marcas de nota | Evita tokens duplicados ("’" vs "'") |
| 5 | Descarte de boilerplate | Tira o título da ata, data, local, lista de presença e linha de assinatura | Não é conteúdo de política |
| 6 | Estrutura | Detecta a seção (A, B, C, D ou títulos antigos) e o número do parágrafo | Permite medir o tom por seção |
| 7 | Sentenças | Divide em sentenças protegendo abreviações e decimais, sem cortar no ";" | O ";" separa cláusulas da mesma ideia |
| 8 | Tokens | Coloca em minúsculas, troca números por `<num>` e remove stopwords, mantendo negações e modais | Entrada para os dicionários e para LDA/STM |
| 9 | Qualidade | Marca sentenças curtas e atas com poucas palavras ou sem seção, e gera o relatório | Conferência manual dirigida |

O código ainda não faz lematização nem stemming, de propósito. O dicionário Loughran–McDonald
trabalha com as formas flexionadas, e os transformers usam o texto cru. Se os modelos de tópicos
precisarem, a lematização entra como etapa separada.

## Saídas

- `documentos.csv`: uma linha por ata, com datas, fonte, contagens e alertas.
- `paragrafos.csv`: uma linha por parágrafo, com seção e número.
- `sentencas.csv`: uma linha por sentença. A coluna `texto` alimenta os modelos e a coluna
  `tokens`, os dicionários.
- `relatorio_qualidade.md`: o resumo e as atas suspeitas.

## Ajustes após teste com os dados reais

Teste feito em 12/12/2026 com as 241 atas em inglês (reuniões 42 a 282, jan/2000 a nov/2026),
conferindo atas de 2000, 2005, 2010, 2018, 2020 e 2022 contra o original. Cada ajuste está
comentado no código com a palavra "Ajuste".

**Fonte e leitura**

1. *Campos da API em inglês.* O HTML da ata vem em `OutrasInformacoes` e as datas em
   `DataReferencia`/`data`; `carregar_registro` passou a aceitar esses nomes. Só as reuniões
   232 em diante têm HTML; as 42 a 231 (190 atas) saem do PDF, e não só as 200 a 231.
2. *Fontes deslocadas nos PDFs de 2000-2005.* Os títulos em negrito vinham com o texto
   deslocado 29 posições ("$JJUHJDWH GHPDQG" = "Aggregate demand") e espaços como "(cid:3)".
   O script testa, fonte por fonte, se o texto deslocado fica mais parecido com inglês e corrige.
3. *Parágrafos no PDF.* O `extract_text` não deixa linha em branco entre parágrafos, e as atas
   sem numeração viravam um bloco por página. Agora o parágrafo termina quando o espaço até a
   próxima linha passa de 1,5 vez o normal da página ou quando a linha termina em ponto antes
   da margem.
4. *Títulos em negrito.* Linha inteira em negrito (até 15 palavras) vira título de seção. É assim
   que as seções das atas de 2000-2015 ("Prices", "Assessment of Inflation Trends"...) são achadas.
5. *Duas colunas (reuniões 200-231).* As linhas das duas colunas saíam misturadas. O script acha a
   calha entre as colunas e lê a coluna da esquerda antes da direita, deixando inteiras as faixas
   de largura total (título, data, presença).
6. *Notas de rodapé no PDF.* Linhas com fonte menor que 85% do corpo do texto são descartadas.
   Cabeçalhos repetidos passaram a ser procurados na página inteira, não só nas 3 primeiras e
   últimas linhas (nas atas em colunas o cabeçalho cai no meio da ordem de leitura).
6b. *Títulos tomados por cabeçalho.* Nas atas de 2014-2016 (reuniões 181 a 199) os títulos
   "Assessment of Inflation Trends" e "Monetary Policy Decision" aparecem no sumário e no texto,
   e a regra de linhas repetidas os apagava; essas atas ficavam sem a seção de política.
   Títulos conhecidos nunca contam como cabeçalho repetido.
7. *Hífen de palavra composta* no fim da linha seguido de maiúscula ("end-" + "May") é mantido.
8. *Letras espaçadas.* Em alguns PDFs de 2000 (reuniões 44 a 49) cada letra saía separada
   ("O t h e r p a r t i c i p a n t s"). Quando mais da metade dos "tokens" da página tem uma
   letra só, a página é lida de novo com tolerância horizontal maior. Títulos espaçados que
   sobram ("P r i c e s") são juntados só se baterem com um título conhecido.

**Normalização e sentenças**

9. *Correção importante:* a regra de marcas de nota apagava decimais ("0.4 p.p." virava
   "0. p.p."; "US$10.2 billion" virava "US$10. billion"). Agora o número só é tratado como
   chamada de nota quando vem colado numa letra ("inflation1", "inflation.2").
10. *Marcadores de item* ("a. Inflation...", "b) Projections...") abrem sentença nova; antes, o
    "a." virava uma sentença de uma palavra. O ";" continua sem cortar.
11. Número de parágrafo colado no texto ("24.The following...") passou a ser reconhecido.

**Estrutura e descarte**

12. *Partes sem conteúdo de política* são descartadas até o próximo título: sumário, presença
    ("In attendance", "Members of the Board", "Department Head(s)", "Other participants"),
    "Acronyms" (glossário das atas de 2003-2015), "Footnotes" e "Meeting information" (estas
    duas vão até o fim da ata no HTML).
13. Novos padrões de boilerplate: cabeçalho "Minutes of the NNth meeting...", data sozinha
    (inclusive "February 4-5, 2020"), assinatura do secretário executivo, aviso "Information for
    unrestricted disclosure", frase-padrão "The members of Copom analyzed the recent performance
    and prospects...", nota "herein referred to as the Copom", cabeçalho "Central Bank of Brazil
    NNNth Copom Meeting", lista de presença em linha corrida ("Fulano - Advisor to the Board..."),
    sigla de departamento sozinha ("(DEBAN)") e sumário das atas antigas (bloco só com nomes de
    seções, sem ponto final).
    Os padrões "Date", "Place", "Time" etc. agora exigem ":" (antes, um parágrafo que começasse
    com "Time lags..." seria apagado).
13b. Títulos partidos em dois blocos ("Update of the Economic Outlook and" + "Copom's Baseline
    Scenario") são emendados; "Copom members" abre lista de presença; linhas com "(cid:N)" (fonte
    que não deu para decodificar) e fragmentos soltos de até 8 palavras sem pontuação final são
    descartados.
14. *Títulos antigos* adicionados a `SECOES_CONHECIDAS`, e "Monetary policy guidelines"
    (2000-2002) entrou em `SECOES_POLITICA`.
15. Na ata 232 o HTML não tem o título "A)"; os parágrafos antes do "B)" recebem a seção
    "Update of economic outlook (título ausente na fonte)".
16. O log passa a sair em UTF-8 também no stderr (acentos no console do Windows).

**Limitações que ficam**

- Os nomes das seções seguem a grafia de cada ata (há variações de maiúsculas e de redação ao
  longo dos anos). Para comparar seções entre períodos, use `secao_politica` ou padronize os nomes.
- Nas atas de 2003 a 2015, a parte "Summary of data analyzed by the Copom" (atividade, crédito,
  setor externo etc.) entra com as suas próprias seções e `secao_politica = False`.
- Nas atas de 2000-2002, letras acentuadas de alguns nomes próprios se perdem no PDF ("S?o Paulo").
- Itens de lista sem marcador separado podem ficar juntos no mesmo parágrafo.

## Referências (a conferir antes de citar)

- SHAH, A.; PARANJAPE, S.; CHAVA, S. Trillion dollar words: a new financial dataset, task & market
  analysis. ACL, 2023.
- KIM, W. et al. Is small really beautiful for central bank communication? Evaluating language
  models for finance. ACM ICAIF, 2024.
- SANTOS, G. M. Reading Copom's tone: a weighted LLM framework for hawkish-dovish sentiment,
  forward guidance, and uncertainty. arXiv, 2026.
- BAIRD, C. The language of central banking. Tese (Doutorado), University of Maryland, 2024.
- LOUGHRAN, T.; McDONALD, B. When is a liability not a liability? Journal of Finance, v. 66,
  n. 1, p. 35–65, 2011.
