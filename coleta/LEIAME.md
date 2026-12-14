# Coleta das atas do Copom (fase 1)

Baixa todas as atas do Copom pela API pública do BCB, salvando o progresso a cada 10 atas.
Se o computador desligar ou a internet cair, basta rodar de novo: ele continua de onde parou.

## Como rodar (Windows, no Prompt ou PowerShell, dentro da pasta `Código\coleta`)

```
pip install -r requirements.txt
python coletar_atas_copom.py --limite 5     # teste rápido com 5 atas
python coletar_atas_copom.py                # coleta completa
```

Opções úteis: `--pdf` (baixa os PDFs também, inclusive das atas já coletadas), `--intervalo 10` (frequência do checkpoint),
`--refazer-erros` (tenta de novo as que falharam).

## Onde ficam os arquivos

`Código\dados\brutos\bcb\atas_copom\`
- `lista_atas.json`: a lista completa devolvida pela API
- `json\ata_NNN.json`: uma ata por arquivo (resposta bruta da API, com o texto)
- `checkpoint.json`: reuniões concluídas e reuniões com erro
- `pdf\ata_NNN.pdf`: PDFs (com `--pdf`; a API só tem link de PDF a partir da reunião 200)
- `coleta.log`: histórico de cada rodada

Os dados são guardados brutos de propósito; a limpeza (HTML → texto) é a próxima etapa.

## Atenção: atas só em PDF

As atas das reuniões **200 a 231** (jul/2016 a jun/2020) vêm da API com `textoAta` vazio;
o texto delas só existe no PDF. Por isso rode uma vez com `--pdf`. Na etapa de limpeza,
essas 32 atas precisam de extração de texto do PDF; as demais saem do HTML do `textoAta`.

Campos de cada ata (`detalhe.conteudo`): `nroReuniao`, `dataReferencia`, `dataPublicacao`,
`titulo`, `urlPdfAta`, `textoAta` (HTML).

## Atas em inglês (Copom minutes)

```
python coletar_atas_copom.py --idioma en --pdf
```

Grava em `Código\dados\brutos\bcb\minutes_copom\`, com a mesma estrutura (`lista_atas.json`,
`json\ata_NNN.json` com `nro_reuniao`, `item_lista` e `detalhe`, `pdf\ata_NNN.pdf`, `checkpoint.json`,
`coleta.log`). Checkpoint e retomada funcionam igual. Sem `--idioma`, o comportamento é o de antes (português).

Os endpoints em inglês não constam do `copom.yaml` dos dados abertos; são os usados pela página
https://www.bcb.gov.br/en/publications/copomminutes:

- Lista: `/api/servico/sitebcb/copomminutes/ultimas?quantidade=1000&filtro=`
- Detalhe: `/api/servico/sitebcb/copomminutes/principal?filtro=IdentificadorUrl eq 'DDMMAAAA'`
  (o `DDMMAAAA` é o fim do campo `LinkPagina` da lista)

Diferenças em relação ao português:
- A lista não traz o número da reunião; ele sai do `Titulo` ("280th Meeting - August 4-5, 2026",
  "45th Copom minutes"). O item "Changes in Copom meetings" (19/01/2000) não é ata e é ignorado.
- Campos do detalhe: `Titulo`, `DataReferencia`, `data` (publicação), `Url` (PDF) e
  `OutrasInformacoes` (HTML da ata, quando existe).
- A série em inglês começa na reunião 42 (jan/2000).
