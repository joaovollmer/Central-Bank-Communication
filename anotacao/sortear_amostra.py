"""Sorteia a amostra de 300 sentenças para anotação humana (fase 3, passo 2).

Estratos: período (2000-2002, 2003-2015 até a reunião 199, 2016-2026 a partir da 200)
x seção de política (60 de política e 40 das demais por período). Exclui frases curtas
(< 6 palavras) e muito longas (> 80). Sementes fixas para que a amostra seja reproduzível.
"""
from pathlib import Path
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
S = pd.read_csv(RAIZ / "dados" / "limpos" / "bcb" / "minutes_copom" / "sentencas.csv")
S["ano"] = S.data_reuniao.str[:4].astype(int)
S["periodo"] = pd.cut(S.ano, [1999, 2002, 2015, 2026], labels=["2000-2002", "2003-2015", "2016-2026"])
S.loc[(S.ano == 2016) & (S.nro_reuniao < 200), "periodo"] = "2003-2015"
S = S[~S.curta & (S.n_palavras >= 6) & (S.n_palavras <= 80)]
partes = []
for p in ["2000-2002", "2003-2015", "2016-2026"]:
    for pol, n in [(True, 60), (False, 40)]:
        g = S[(S.periodo == p) & (S.secao_politica == pol)]
        partes.append(g.sample(n, random_state=2026))
A = pd.concat(partes).sample(frac=1, random_state=7).reset_index(drop=True)
A.insert(0, "n", range(1, len(A) + 1))
A[["n", "id_sentenca", "nro_reuniao", "data_reuniao", "periodo", "secao", "secao_politica", "texto"]] \
    .to_csv(Path(__file__).parent / "amostra_300.csv", index=False, encoding="utf-8-sig")
print(len(A), "frases sorteadas")
