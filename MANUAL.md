# Manual do projeto — Comunicação dos bancos centrais

Leitura de 10 minutos para quem chega agora. Explica o que o projeto faz, onde está cada coisa,
o que você precisa fazer e, principalmente, como decidir se uma frase é hawkish, dovish ou neutra.

---

## 1. O que o projeto faz

O projeto mede o **tom** da comunicação dos bancos centrais: se o banco está sinalizando juros
mais altos ou juros mais baixos. Depois, relaciona esse tom com a inflação. Começamos pelo
**Banco Central do Brasil (Copom)**, com as atas em inglês de 2000 a 2026. Em seguida vêm mais
sete bancos: Nova Zelândia, Canadá, Reino Unido, Suécia, Austrália, Chile e Estados Unidos.

| Fase | O que faz | Situação |
|---|---|---|
| 1. Coleta | Baixa as atas do site do BCB | Pronta (241 atas em inglês, 262 em português) |
| 2. Limpeza | Transforma cada ata em frases limpas | Pronta (39.691 frases) |
| 3. Tom | Classifica cada frase como hawkish, dovish ou neutra e calcula um índice por ata | **Em andamento: anotação humana** |
| 4 a 7 | Outras medidas de texto, outros bancos, impacto na inflação, painel | A fazer |

---

## 2. Onde está cada coisa (pasta `Código`)

```
Código/
├── MANUAL.md                  ← este arquivo
├── coleta/                    Fase 1: baixa as atas
│   └── coletar_atas_copom.py
├── limpeza/                   Fase 2: limpa e divide em frases
│   ├── limpar_atas.py
│   └── PROTOCOLO_LIMPEZA.md   as regras de limpeza e as referências
├── anotacao/                  Fase 3: planilhas para as pessoas anotarem   ← COMECE AQUI
│   ├── anotacao_copom_anotador_A.xlsx
│   └── anotacao_copom_anotador_B.xlsx
├── dados/
│   ├── brutos/bcb/            atas como vieram do BCB (NÃO EDITE)
│   │   ├── atas_copom/        em português
│   │   └── minutes_copom/     em inglês
│   └── limpos/bcb/minutes_copom/
│       ├── sentencas.csv      uma frase por linha (a base da análise)
│       ├── paragrafos.csv
│       └── documentos.csv     uma linha por ata
└── _backup_2026-12-12/        versões antigas dos códigos
```

> **No GitHub:** `dados/brutos` e `_backup_*` não são versionados, porque são grandes e podem ser
> refeitos. Para recriar os dados brutos, rode `python coleta/coletar_atas_copom.py --idioma en --pdf`
> (inglês) e `python coleta/coletar_atas_copom.py --pdf` (português). Os dados limpos já estão no repositório.

**Regras da casa:**
- Nunca edite nada dentro de `dados/brutos`. Ali fica o original, e é a partir dele que tudo pode ser refeito.
- Cada pasta tem um `LEIAME.md` explicando como rodar o código dela.
- Para rodar um código, você precisa do Python 3.10 ou mais novo. Entre na pasta e rode
  `pip install -r requirements.txt` e depois `python <arquivo>.py`.

---

## 3. O que você precisa fazer agora: anotar 300 frases

1. Abra `anotacao/anotacao_copom_anotador_A.xlsx` (ou o **B**, se você for a segunda pessoa).
2. Leia a aba **Guia** e depois a seção 4 deste manual.
3. Na aba **Anotar**, leia cada frase (coluna B) e a sugestão do LLM (coluna C).
   Escolha a sua etiqueta na **coluna amarela D**: confirme a sugestão se concordar e troque se discordar.
4. Use a coluna E para anotar dúvidas.
5. Não olhe o arquivo da outra pessoa e não converse sobre as frases até as duas terminarem.
6. Salve com o seu nome no fim (por exemplo, `..._A_joao.xlsx`) na mesma pasta.

Isso leva cerca de 2 horas e pode ser feito em partes. **O que vale é a sua leitura.** A
sugestão do LLM é só um palpite, e a anotação existe justamente para descobrir quando ele erra.

---

## 4. Como decidir: hawkish, dovish, neutra ou fora de contexto

### A ideia em uma frase

Leia a frase e pergunte: **"Depois de ler isto, eu esperaria juros mais altos, juros mais
baixos, ou não dá para dizer?"**

- **Hawkish** (falcão): aponta para **juros mais altos** ou **juros altos por mais tempo**. O banco está preocupado com a inflação.
- **Dovish** (pomba): aponta para **juros mais baixos**. O banco está mais tranquilo com a inflação ou preocupado com a economia fraca.
- **Neutra**: fala de economia ou de política monetária, mas **sem apontar direção**.
- **Fora de contexto**: não tem nada a ver com o tom da política.

### Por que uma frase sobre a economia pode ser hawkish ou dovish

O banco central sobe os juros quando teme **inflação alta** e corta quando a **inflação está
controlada** ou a **economia está fraca**. Por isso, mesmo uma frase que só descreve a economia
carrega um sinal. Inflação subindo, por exemplo, prepara o terreno para juros mais altos.

| Tema da frase | É **hawkish** quando... | É **dovish** quando... |
|---|---|---|
| Decisão de juros | sobe a Selic ou sinaliza alta | corta a Selic ou sinaliza corte |
| Inflação | sobe, fica acima da meta ou surpreende para cima | cai, fica abaixo da meta ou surpreende para baixo |
| Expectativas e projeções | estão acima da meta ou subindo; "deanchoring" | estão na meta ou caindo |
| Riscos | "upside risks", risco de mais inflação | "downside risks", risco de menos inflação |
| Atividade e demanda | economia aquecida, crescendo forte, consumo e crédito fortes | economia fraca, desacelerando, com ociosidade ("slack", "idleness") |
| Emprego e salários | desemprego caindo, salários pressionando custos | desemprego subindo, mercado de trabalho fraco |
| Câmbio | real se desvalorizando (encarece importados) | real se valorizando |
| Política fiscal | gastos expansionistas, dúvidas sobre a dívida | ajuste fiscal, metas cumpridas que aliviam pressões |
| Choques de oferta | alta de petróleo, alimentos ou energia | safra boa, queda de commodities |

### Exemplos tirados das atas

| Frase (resumida) | Etiqueta | Por quê |
|---|---|---|
| "Copom decided to increase the Selic rate by 0.25 p.p. to 15.00% p.a." | **Hawkish** | Subiu os juros |
| "Services inflation ... remains above the level required to meet the inflation target" | **Hawkish** | Inflação acima da meta |
| "The Committee will remain vigilant and will not hesitate to resume the tightening cycle" | **Hawkish** | Ameaça subir os juros |
| "...lowering the Selic rate by 0.50 percentage point." | **Dovish** | Cortou os juros |
| "The loss of domestic demand dynamism ... resulting in reduction of inflationary pressures." | **Dovish** | Economia fraca, menos inflação |
| "Monthly inflation has been falling this year." | **Dovish** | Inflação caindo |
| "Copom decided to maintain the Selic rate at 15.00% p.a." | **Neutra** | Manteve os juros, sem sinal de direção |
| "Monetary policy has the flexibility to react to risks in both directions." | **Neutra** | Sinal para os dois lados |
| "The Committee analyzed several prospective scenarios..." | **Neutra** | Só descreve o processo |
| "The following members of the Committee voted for this decision: ..." | **Fora de contexto** | Lista de nomes |
| "The sales of NTN-Bs ... totaled R$0.9 billion." | **Fora de contexto** | Operação de títulos, não é sobre o tom |

### Regras para os casos difíceis

1. **Julgue a frase sozinha.** Não tente adivinhar o resto do parágrafo.
2. **Frases com "although", "despite" ou "notwithstanding":** vale a parte principal, que costuma vir depois da ressalva.
   *"Despite the moderation signs, ... wages dynamics remains originating inflationary cost pressures."* → **Hawkish**.
3. **Sinais iguais para os dois lados:** marque **Neutra**.
4. **Manter os juros** é **Neutra**, a menos que a frase diga para onde vai depois.
   *"...maintain ... and two votes in favor of raising"* → ainda **Neutra**, porque a maioria manteve. Explique na coluna de comentário.
5. **Dados de outros países** (EUA, China, Japão) seguem a mesma tabela, porque o Copom lê a economia mundial como pressão sobre a inflação no Brasil: mundo desacelerando é **Dovish** e mundo aquecido é **Hawkish**. Se for só um número sem tendência, é **Neutra**.
6. **Dado sem tendência** ("o índice ficou em 0,75%") é **Neutra**. Dado com tendência ("subiu", "caiu", "acima da meta") segue a tabela acima.
7. **Neutra ou fora de contexto?** Se a frase fala de economia, é Neutra. Se é procedimento, nome, operação de títulos ou texto quebrado, é Fora de contexto.
8. **Incerteza sozinha** ("uncertainty remains high", "calls for caution") é **Neutra**. A frase só ganha direção quando diz incerteza *sobre o quê*: por exemplo, "risco de inflação maior" é Hawkish.

### Como conferir a sugestão do LLM em 3 passos

1. Leia a frase **antes** de olhar a sugestão e forme a sua opinião.
2. Compare com a sugestão. Se coincidir, confirme. Se não coincidir, fique com a sua.
3. Em caso de dúvida, use as regras acima e anote o motivo no comentário.

Os erros mais comuns do LLM são:
- chamar de **hawkish** toda frase que menciona "inflation", mesmo quando ela está caindo;
- marcar **neutra** uma frase sobre atividade forte ou fraca;
- confundir **tom** com **sentimento**: "a economia vai bem" é uma frase *positiva*, mas é *hawkish*, porque economia aquecida pressiona a inflação.

---

## 5. O que acontece depois da anotação

1. Comparamos as etiquetas das duas pessoas e calculamos a concordância (α de Krippendorff). Acima de 0,67 é considerado confiável.
2. As frases em que vocês discordaram são decididas em conjunto.
3. O resultado vira o **gabarito**. Testamos três métodos contra ele: um dicionário, um modelo treinado nas atas do Fed e um modelo ajustado às atas do Copom.
4. O melhor método classifica as 39.691 frases, e daí sai o **índice de tom do Copom** de 2000 a 2026.

O plano completo e as referências estão nos documentos do projeto: o plano geral e o da fase 3.
