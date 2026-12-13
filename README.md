# Central-Bank-Communication

Repositório da pesquisa acadêmica sobre a comunicação dos bancos centrais ao redor do mundo e os seus impactos na economia. O projeto é uma iniciação científica da UCP (Economia).

O objetivo é medir com machine learning, em Python, o tom das atas, comunicados, relatórios e discursos de bancos centrais sob metas de inflação (hawkish ou dovish) e relacionar esse tom com a inflação. O primeiro caso é o **Banco Central do Brasil (Copom)**, com as atas em inglês de 2000 a 2026. Os próximos bancos são Nova Zelândia, Canadá, Reino Unido, Suécia, Austrália, Chile e EUA.

**Comece pelo [MANUAL.md](MANUAL.md)**, que explica o projeto, as pastas, o que fazer agora e como classificar uma frase.

| Pasta | Fase | Conteúdo |
|---|---|---|
| `coleta/` | 1 | Coletor das atas do Copom pela API do BCB, com checkpoint e retomada |
| `limpeza/` | 2 | Limpeza e divisão das atas em frases; protocolo baseado na literatura |
| `dados/limpos/` | 2 | 241 atas em inglês: 11.421 parágrafos e 39.691 frases |
| `anotacao/` | 3 | Amostra de 300 frases e planilhas para a anotação humana do tom |

Requer Python 3.10 ou mais novo. Cada pasta tem um `LEIAME.md` com os comandos.
