"""
Limpeza das atas do Copom para análise de tom (hawkish/dovish), sentimento e texto.

Fase 2 do projeto "Taxonomia da comunicação de bancos centrais".
O protocolo completo, com as referências da literatura, está em PROTOCOLO_LIMPEZA.md.

Entrada (a mesma estrutura gravada pelo coletor):
    <entrada>/json/ata_NNN.json   resposta bruta da API (texto da ata em HTML, quando existe)
    <entrada>/pdf/ata_NNN.pdf     PDF da ata (usado quando o HTML vem vazio)

Saída em <saida>/ (CSV em UTF-8; também Parquet se o pyarrow estiver instalado):
    documentos.csv   uma linha por ata: datas, fonte (html/pdf), contagens, alertas
    paragrafos.csv   uma linha por parágrafo: seção, número do parágrafo, texto
    sentencas.csv    uma linha por sentença: texto limpo (para transformers/LLM),
                     tokens (para dicionários e tópicos), flags de qualidade
    relatorio_qualidade.md   resumo e lista de atas suspeitas para conferir à mão

Duas camadas de texto, de propósito:
    - texto        : sentença com maiúsculas, pontuação, números e negações preservados.
                     É o que entra em FinBERT / RoBERTa / LLM (o contexto importa).
    - tokens       : minúsculas, sem stopwords (exceto negações e modais), números -> <num>.
                     É o que entra em Loughran-McDonald, léxicos hawkish-dovish e LDA/STM.

Uso:
    python limpar_atas.py --entrada ..\\dados\\brutos\\bcb\\minutes_copom --saida ..\\dados\\limpos\\bcb\\minutes_copom
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

log = logging.getLogger("limpeza")

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA_PADRAO = RAIZ / "dados" / "brutos" / "bcb" / "minutes_copom"
SAIDA_PADRAO = RAIZ / "dados" / "limpos" / "bcb" / "minutes_copom"

MIN_CHARS_HTML = 2000          # HTML com menos que isso é tratado como vazio -> usa o PDF
MIN_TOKENS_SENTENCA = 4        # abaixo disso a sentença é marcada como "curta" (Santos, 2026)
MIN_PALAVRAS_DOC = 800         # ata com menos palavras que isso vai para a lista de suspeitas

# ------------------------------------------------------------------ vocabulário

# Stopwords em inglês SEM negações e modais: "not", "no", "may", "could", "should"...
# carregam tom e incerteza (Loughran e McDonald, 2011; Kim et al., 2024 avisam que remover
# stopwords às cegas apaga negação).
STOPWORDS_EN = set("""
a about above after again against all am an and any are as at be because been before being
below between both but by did do does doing down during each few for from further had has have
having he her here hers herself him himself his how i if in into is it its itself just me more
most my myself of off on once only or other our ours ourselves out over own same she so some such
than that the their theirs them themselves then there these they this those through to too under
until up very was we were what when where which while who whom why with you your yours yourself
yourselves also per s t
""".split())
MANTER = {"not", "no", "nor", "never", "without", "against", "may", "might", "could", "would",
          "should", "must", "can", "will", "shall", "further", "more", "most", "less", "least",
          "above", "below", "up", "down", "over", "under"}
STOPWORDS_EN -= MANTER

# Abreviações que não terminam sentença.
ABREVIACOES = ["U.S.", "U.K.", "e.g.", "i.e.", "etc.", "vs.", "No.", "no.", "Nos.", "p.p.", "pp.",
               "Jan.", "Feb.", "Mar.", "Apr.", "Jun.", "Jul.", "Aug.", "Sep.", "Sept.", "Oct.",
               "Nov.", "Dec.", "Mr.", "Mrs.", "Ms.", "Dr.", "Prof.", "St.", "approx.", "est.",
               "a.m.", "p.m.", "Inc.", "Ltd.", "Co.", "Corp.", "Fig.", "fig.", "cf.", "al.", "Art."]

# Linhas de cabeçalho/rodapé e de presença que não são conteúdo de política.
PADROES_BOILERPLATE = [
    r"^minutes of the \d+(st|nd|rd|th)? (meeting )?of the (monetary policy committee|copom)",
    r"^\d+(st|nd|rd|th)? meeting\b.*copom",
    # Ajuste: exige ":" (sem ele, "Time lags between..." ou "Present..." seriam apagados).
    r"^(date|dates|place|meeting place|time|starting and ending times?|in attendance|"
    r"members of the copom|department heads|other participants|attendees?|present|"
    r"called to order|adjourned)\s*:",
    r"^banco central (do|.o) brasil\b.{0,40}$",
    r"^monetary policy committee \(copom\)$",
    r"^meeting of the banco central",
    r"^central bank of brazil\s*$",
    r"^central bank of brazil\b.{0,30}meeting\s*$",            # cabeçalho das atas 2016-2020
    r"^\d+(st|nd|rd|th)? copom meeting\s*$",
    r"^m i n u t e s\b",                                        # título espaçado (2000-2002)
    r"^(january|february|march|april|may|june|july|august|september|october|november|"
    r"december) \d{1,2}(st|nd|rd|th)?(\s*(-|and)\s*\d{1,2}(st|nd|rd|th)?)?,? \d{4}\.?$",  # data sozinha
    r"^minutes of the \d+",                                     # título com sufixo corrompido
    r"^banco central do brasil\W*\d+(st|nd|rd|th)? copom meeting",
    r"^place\b.{0,20}headquarters",
    r"^\([A-Z]{3,8}\)$",                                        # sigla de departamento sozinha
    r"\(cid:\d+\)",                                              # fonte que não deu para decodificar
    r"^information for unrestricted disclosure",
    r"^the members of (the )?copom analy[sz]ed the recent performance and prospects",  # frase fixa (HTML)
    r"best effort to provide an english version",                 # aviso no rodapé (2000-2002)
    r"^.{0,60}\bexecutive secretary( of (the )?copom)?\s*$",   # assinatura
    r"^page \d+( of \d+)?$",
    r"^\d+\s*$",
    r"^www\.bcb\.gov\.br",
    r"^(the )?minutes of the copom meetings? are published",
    r"^(brasília|brasilia)\s*[,–-]",
]
RE_BOILERPLATE = [re.compile(p, re.I) for p in PADROES_BOILERPLATE]

# Títulos de seção: "A) Update of economic outlook...", "B. Scenarios...", "Inflation outlook"
RE_SECAO_LETRA = re.compile(r"^\(?([A-H])[\)\.]\s+([A-Z].{3,120})$")
SECOES_CONHECIDAS = [
    "update of economic outlook", "recent developments", "scenarios and risk assessment",
    "risk assessment", "discussion about the conduct of monetary policy",
    "monetary policy decision", "inflation outlook", "prices evolution", "economic activity",
    "external environment", "external sector", "monetary policy implementation",
    "labor market", "credit and default", "the financial market", "public finances",
    "assessment of inflation trends", "evolution of inflation", "aggregate demand and supply",
    "market expectations", "conduct of monetary policy", "implementation of monetary policy",
    "scenarios and risk analysis", "balance of risks",
    # Títulos das atas antigas (2000-2015), conferidos nos PDFs:
    "prices", "prospective assessment of inflation trends", "money market and open market operations",
    "monetary policy guidelines", "recent evolution of inflation", "summary of data analyzed by the copom",
    "inflation", "credit and delinquency rates", "foreign trade and balance of payments",
    "foreign trade and international reserves", "surveys and expectations", "recent economic developments",
    "risks around baseline inflation scenario", "update of the economic outlook",
]
# Títulos que abrem partes sem conteúdo de política: sumário, presença, rodapé, informações da
# reunião. Tudo o que vem abaixo deles é descartado até o próximo título de verdade.
RE_SECAO_DESCARTE = re.compile(r"^\W?(summary|in attendance|members of the (board|committee|copom)|"
                               r"d?epartment heads?|other participants|meeting information|footnotes?|"
                               r"executive secretariat|acronyms|abbreviations|copom members)\b", re.I)

# Ajuste: trechos fixos que aparecem no meio de blocos curtos (até 80 palavras): cabeçalho das
# atas de 2000-2003, frase-padrão de abertura, nota "herein referred to" (2016-2020).
PADROES_BOILERPLATE_CURTOS = [
    r"minutes of the \d+\s*(st|nd|rd|th)? meeting of the",
    r"analy[sz]ed the recent (performance|evolution)( of)? and (the )?(prospects|outlook) for the brazilian",
    r"herein referred to as the \"copom\"",
    r"information for unrestricted disclosure",
]
RE_BOILERPLATE_CURTOS = [re.compile(p, re.I) for p in PADROES_BOILERPLATE_CURTOS]
# Lista de presença em linha corrida: "Fulano - Advisor to the Board Beltrano - Press Officer..."
RE_CARGO = re.compile(r" - (advisor|special advisor|head|deputy|chief|press|executive secretary|"
                      r"consultor|assessor|secret[aá]ri|[a-z]+ department|department of)", re.I)
SECOES_POLITICA = ("conduct of monetary policy", "monetary policy decision", "monetary policy implementation",
                   "implementation of monetary policy", "policy decision", "monetary policy guidelines")


# ------------------------------------------------------------------ normalização

def normalizar_unicode(t: str) -> str:
    t = unicodedata.normalize("NFKC", t)
    trocas = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
              "—": " - ", "−": "-", " ": " ", "​": "", "﻿": "",
              "•": " ", "­": ""}
    for a, b in trocas.items():
        t = t.replace(a, b)
    return t


def limpar_espacos(t: str) -> str:
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    return t.strip()


def corrigir_colagens(t: str) -> str:
    """Ponto colado na próxima frase ('rates.The') vira 'rates. The' (problema citado por
    Santos, 2026). Não mexe em números (3.5), siglas (U.S.) nem domínios."""
    return re.sub(r"(?<=[a-z\)%])\.(?=[A-Z][a-z])", ". ", t)


def remover_marcas_rodape(t: str) -> str:
    # "inflation1 " ou "inflation.2 " com número sobrescrito de nota; só remove 1-2 dígitos
    # grudados em palavra seguidos de espaço/pontuação, sem mexer em anos e valores.
    # Ajuste: a regra original olhava só o caractere anterior, então "0.4 p.p." virava
    # "0. p.p." e "US$10.2 billion" virava "US$10. billion". Agora o ponto/vírgula antes do
    # número só conta se vier logo depois de uma letra ("inflation.2 ").
    t = re.sub(r"(?<=[a-z])(\d{1,2})(?=[\s\.,;:]|$)", "", t)
    t = re.sub(r"(?<=[a-z][\.,;:])(\d{1,2})(?=\s|$)", "", t)
    return re.sub(r"\[\d{1,2}\]", "", t)


# ------------------------------------------------------------------ extração

def extrair_html(html: str) -> list[str]:
    """HTML -> lista de blocos (parágrafos, títulos, itens), preservando a quebra entre eles."""
    from bs4 import BeautifulSoup
    sopa = BeautifulSoup(html, "html.parser")
    for tag in sopa(["script", "style", "noscript", "img", "figure", "table"]):
        # Tabelas da ata são dados numéricos, não discurso; ficam fora do texto.
        tag.decompose()
    for sup in sopa.find_all("sup"):
        sup.decompose()                         # chamadas de nota de rodapé
    blocos = []
    for el in sopa.find_all(["h1", "h2", "h3", "h4", "h5", "p", "li", "div"]):
        if el.name == "div" and el.find(["p", "li", "div", "h1", "h2", "h3", "h4"]):
            continue                            # div container: o conteúdo sai pelos filhos
        texto = el.get_text(" ", strip=True)
        if texto:
            blocos.append(texto)
    if not blocos:
        blocos = [b for b in sopa.get_text("\n").split("\n") if b.strip()]
    return blocos


_RE_CID = re.compile(r"^\(cid:(\d+)\)$")
_RE_PALAVRAS_COMUNS = re.compile(r"\b(the|and|of|in|to|on|for|with|meeting|copom|inflation|"
                                 r"board|prices|rate|market|monetary|policy)\b", re.I)


def _deslocar(texto: str, desloc: int = 29) -> str:
    """Fontes em negrito embutidas nos PDFs antigos (2000-2005) vêm com o texto deslocado
    29 posições ("$JJUHJDWH" = "Aggregate") e com espaços como "(cid:3)"."""
    m = _RE_CID.match(texto)
    if m:
        return chr(int(m.group(1)) + desloc)
    return "".join(chr(ord(c) + desloc) if 32 <= ord(c) + desloc < 127 else c for c in texto)


def _corrigir_fontes_deslocadas(pdf) -> int:
    """Detecta, por fonte, se o texto fica mais "inglês" depois do deslocamento e, se sim,
    corrige os caracteres dessa fonte no próprio objeto do pdfplumber. Devolve quantas fontes
    foram corrigidas."""
    por_fonte: dict[str, list] = {}
    for pg in pdf.pages:
        for ch in pg.chars:
            por_fonte.setdefault(ch.get("fontname", ""), []).append(ch)
    corrigidas = 0
    for fonte, chars in por_fonte.items():
        bruto = "".join(c["text"] if not _RE_CID.match(c["text"]) else " " for c in chars)
        desl = "".join(_deslocar(c["text"]) for c in chars)
        tem_cid = any(_RE_CID.match(c["text"]) for c in chars)
        ganho = len(_RE_PALAVRAS_COMUNS.findall(desl)) - len(_RE_PALAVRAS_COMUNS.findall(bruto))
        if ganho > 0 and (tem_cid or len(chars) >= 20):
            for c in chars:
                c["text"] = _deslocar(c["text"])
            corrigidas += 1
    return corrigidas


MARCA_TITULO = "\u0001"     # prefixo dos blocos que eram linhas em negrito no PDF (títulos)
RE_NEGRITO = re.compile(r"bold|negrito|black|heavy|demi", re.I)


def _regioes_da_pagina(pg) -> list:
    """Atas de 2016 a 2020 (reuniões 200-231) são diagramadas em duas colunas, às vezes com
    faixas de largura total (título, data, presença). Divide a página em faixas horizontais:
    faixa de largura total sai inteira; faixa em duas colunas sai coluna esquerda e depois a
    direita. Página de uma coluna sai inteira."""
    palavras = pg.extract_words(x_tolerance=1.5, y_tolerance=3)
    if len(palavras) < 30:
        return [pg]
    # Calha entre as colunas: a faixa vertical (entre 35% e 65% da largura) cortada pelo menor
    # número de palavras. Se nenhuma faixa fica quase vazia, a página tem uma coluna só.
    xs = range(int(0.35 * pg.width), int(0.65 * pg.width), 2)
    cortes = {x: sum(1 for w in palavras if w["x0"] < x < w["x1"]) for x in xs}
    minimo = min(cortes.values())
    if minimo > max(2, 0.02 * len(palavras)):
        return [pg]
    vazios = [x for x, n in cortes.items() if n <= minimo + 1]
    blocos_x, atual = [], [vazios[0]]
    for x in vazios[1:]:
        if x - atual[-1] <= 2:
            atual.append(x)
        else:
            blocos_x.append(atual)
            atual = [x]
    blocos_x.append(atual)
    maior = max(blocos_x, key=len)
    meio = (maior[0] + maior[-1]) / 2
    linhas: dict[int, list] = {}
    for w in palavras:
        linhas.setdefault(round(w["top"] / 3), []).append(w)
    tipos = []                                  # (top, bottom, "cheia" | "colunas" | "?")
    for _, ws in sorted(linhas.items()):
        ws.sort(key=lambda w: w["x0"])
        top, bottom = min(w["top"] for w in ws), max(w["bottom"] for w in ws)
        if any(w["x0"] < meio - 2 and w["x1"] > meio + 2 for w in ws):
            tipo = "cheia"
        elif all(w["x1"] <= meio for w in ws):
            tipo = "?"                          # só coluna esquerda: ambíguo
        elif all(w["x0"] >= meio for w in ws):
            tipo = "colunas"
        else:
            esq = max((w["x1"] for w in ws if w["x1"] <= meio), default=meio)
            dir_ = min((w["x0"] for w in ws if w["x0"] >= meio), default=meio)
            tipo = "colunas" if dir_ - esq >= 10 else "cheia"
        tipos.append([top, bottom, tipo])
    n_col = sum(t[2] == "colunas" for t in tipos)
    if n_col < 0.3 * len(tipos):
        return [pg]
    for t in tipos:                             # linhas ambíguas acompanham a faixa de colunas
        if t[2] == "?":
            t[2] = "colunas"
    faixas = []
    for top, bottom, tipo in tipos:
        if faixas and faixas[-1][2] == tipo:
            faixas[-1][1] = max(faixas[-1][1], bottom)
        else:
            faixas.append([top, bottom, tipo])
    regioes = []
    for i, (top, bottom, tipo) in enumerate(faixas):
        y0 = 0 if i == 0 else top - 1
        y1 = pg.height if i == len(faixas) - 1 else faixas[i + 1][0] - 1
        if tipo == "cheia":
            regioes.append(pg.crop((0, y0, pg.width, y1)))
        else:
            regioes.append(pg.crop((0, y0, meio, y1)))
            regioes.append(pg.crop((meio, y0, pg.width, y1)))
    return regioes


def _linhas_pdf(caminho: Path) -> list[list[dict]]:
    """Linhas de cada página com a geometria: distância para a linha anterior, fim da linha
    (x1) e se a linha inteira está em negrito (título de seção nas atas em PDF)."""
    import pdfplumber
    paginas = []
    with pdfplumber.open(str(caminho)) as pdf:
        _corrigir_fontes_deslocadas(pdf)
        for pg in pdf.pages:
            # Tira texto girado (tarjas laterais) e caracteres duplicados (texto com "sombra").
            pg = pg.filter(lambda o: o.get("object_type") != "char" or o.get("upright", True))
            pg = pg.dedupe_chars(tolerance=1)
            linhas = []
            for reg in _regioes_da_pagina(pg):
                anterior = None
                lns = reg.extract_text_lines(x_tolerance=1.5, y_tolerance=3)
                # Ajuste: em alguns PDFs de 2000 (reuniões 44-49) o espaçamento entre letras é
                # largo e cada letra sai separada ("O t h e r"). Nesses casos, lê de novo com
                # tolerância maior.
                toks = [t for ln in lns for t in ln["text"].split()]
                if toks and sum(len(t) == 1 for t in toks) > 0.5 * len(toks):
                    lns = reg.extract_text_lines(x_tolerance=3, y_tolerance=3)
                for ln in lns:
                    chars = [c for c in ln["chars"] if c["text"].strip()]
                    negrito = bool(chars) and all(RE_NEGRITO.search(c.get("fontname", "")) for c in chars)
                    tamanhos = sorted(c.get("size", 0) for c in chars) or [0]
                    linhas.append({"texto": ln["text"].strip(), "negrito": negrito,
                                   "tamanho": tamanhos[len(tamanhos) // 2],
                                   "x1": ln["x1"] - reg.bbox[0], "largura": reg.width,
                                   "gap": None if anterior is None else ln["top"] - anterior})
                    anterior = ln["bottom"]
            paginas.append(linhas)
    return paginas


def extrair_pdf(caminho: Path) -> list[str]:
    """PDF -> lista de blocos. Remove cabeçalhos/rodapés repetidos, números de página,
    junta hifenização de fim de linha e remonta parágrafos a partir das linhas.

    O parágrafo termina quando o espaço até a próxima linha é bem maior que o normal da página,
    ou quando a linha termina em ponto antes da margem direita. Linhas todas em negrito saem como
    blocos à parte, marcados com MARCA_TITULO (títulos de seção)."""
    try:
        paginas = _linhas_pdf(caminho)
    except Exception as e:  # pdfplumber ausente ou PDF problemático -> pypdf, sem geometria
        log.warning("pdfplumber falhou em %s (%s); tentando pypdf.", caminho.name, e)
        from pypdf import PdfReader
        paginas = [[{"texto": l.strip(), "negrito": False, "x1": 0, "largura": 0, "gap": None}
                    for l in (p.extract_text() or "").split("\n")] for p in PdfReader(str(caminho)).pages]

    # Linhas curtas que se repetem em muitas páginas = cabeçalho/rodapé. Procura na página
    # inteira, e não só nas bordas, porque nas atas em duas colunas o cabeçalho pode sair no
    # meio da ordem de leitura.
    contagem = Counter()
    for linhas in paginas:
        bordas = [l["texto"] for l in linhas if l["texto"] and len(l["texto"].split()) <= 12]
        contagem.update(set(re.sub(r"\d+", "#", b) for b in bordas))
    limite = max(2, int(0.4 * len(paginas)))
    # Ajuste: título de seção que também aparece no sumário (atas de 2014-2016) se repete em 2
    # páginas e era apagado como cabeçalho; títulos conhecidos nunca contam como repetidos.
    repetidas = {l for l, n in contagem.items() if n >= limite
                 and not detectar_secao(l.replace("#", "1")) and l.lower().strip() not in SECOES_CONHECIDAS}

    # Corpo do texto = tamanho de fonte mais comum; linhas bem menores são notas de rodapé.
    todos = Counter(round(l.get("tamanho", 0)) for linhas in paginas for l in linhas if l.get("tamanho"))
    corpo = todos.most_common(1)[0][0] if todos else 0

    linhas_ok = []
    for linhas in paginas:
        gaps = sorted(l["gap"] for l in linhas if l["gap"] is not None and l["gap"] > 0)
        gap_normal = gaps[len(gaps) // 2] if gaps else None
        margens: dict = {}                      # margem direita de cada largura de região
        for l in linhas:
            margens[l.get("largura")] = max(margens.get(l.get("largura"), 0), l["x1"])
        anterior = None
        for l in linhas:
            s = l["texto"]
            if not s:
                linhas_ok.append("")
                continue
            if re.sub(r"\d+", "#", s) in repetidas or re.fullmatch(r"\d{1,3}", s):
                continue
            if corpo and l.get("tamanho") and l["tamanho"] < 0.85 * corpo:
                continue                        # nota de rodapé (fonte menor)
            quebra = False
            if anterior is not None:
                if gap_normal and l["gap"] is not None and l["gap"] > 1.5 * gap_normal + 2:
                    quebra = True               # espaço entre parágrafos
                elif (re.search(r"[\.\?\!:]\"?$", anterior["texto"]) and margens.get(anterior.get("largura"))
                      and anterior["x1"] < 0.85 * margens[anterior.get("largura")]):
                    quebra = True               # última linha (curta) do parágrafo
                elif l["negrito"] != anterior["negrito"]:
                    quebra = True               # entra ou sai de um título
            if quebra:
                linhas_ok.append("")
            linhas_ok.append((MARCA_TITULO if l["negrito"] and len(s.split()) <= 15 else "") + s)
            anterior = l
        linhas_ok.append("")                    # fim de página separa blocos

    # Remonta parágrafos: linha que termina sem ponto continua na próxima.
    blocos, atual = [], ""
    for s in linhas_ok:
        if not s:
            if atual:
                blocos.append(atual)
                atual = ""
            continue
        if atual.startswith(MARCA_TITULO) and s.startswith(MARCA_TITULO):
            s = s[1:]                           # título em mais de uma linha
        novo_paragrafo = bool(re.match(r"^(\d{1,3}\.\s|\(?[A-H][\)\.]\s)", s))
        if atual and novo_paragrafo:
            blocos.append(atual)
            atual = s
        elif atual.endswith("-") and s[:1].islower():
            atual = atual[:-1] + s              # hifenização de fim de linha
        elif atual.endswith("-") and s[:1].isupper():
            atual += s                          # ajuste: hífen de palavra composta ("end-May")
        elif atual:
            atual += " " + s
        else:
            atual = s
    if atual:
        blocos.append(atual)
    # Parágrafos partidos na virada de página: junta se o bloco não termina em pontuação
    # e o próximo não é título nem parágrafo numerado.
    juntos = []
    for b in blocos:
        if (juntos and not juntos[-1].startswith(MARCA_TITULO) and not b.startswith(MARCA_TITULO)
                and not re.search(r"[\.\:\;\?\!\"]$", juntos[-1])
                and not re.match(r"^\d{1,3}\.\s", b)
                and (b[:1].islower() or len(juntos[-1].split()) >= 8)):
            if juntos[-1].endswith("-") and b[:1].islower():
                juntos[-1] = juntos[-1][:-1] + b    # hifenização na virada de página
            else:
                juntos[-1] += " " + b
        else:
            juntos.append(b)
    return juntos


# ------------------------------------------------------------------ estrutura

def eh_boilerplate(bloco: str) -> bool:
    b = bloco.strip()
    if any(r.search(b) for r in RE_BOILERPLATE):
        return True
    # Ajuste: sumário das atas antigas = só nomes de seções, sem ponto final.
    n_titulos = sum(s in b.lower() for s in SECOES_CONHECIDAS if len(s) > 8)
    if len(b.split()) <= 90 and (n_titulos >= 4 or (n_titulos >= 3 and not b.endswith("."))):
        return True
    return len(b.split()) <= 80 and any(r.search(b) for r in RE_BOILERPLATE_CURTOS)


def detectar_secao(bloco: str) -> str | None:
    b = bloco.strip().rstrip(":")
    m = RE_SECAO_LETRA.match(b)
    if m and len(b.split()) <= 18 and not b.endswith("."):
        return m.group(2).strip()
    baixo = b.lower()
    if len(b.split()) <= 12 and not b.endswith("."):
        for s in SECOES_CONHECIDAS:
            if baixo == s or baixo.startswith(s):
                return b
    return None


def eh_lista_de_nomes(bloco: str) -> bool:
    """Lista de presença: muitos nomes próprios e quase nenhum verbo/ponto final."""
    palavras = bloco.split()
    if len(palavras) < 6:
        return False
    if len(RE_CARGO.findall(bloco)) >= 2:   # ajuste: nomes seguidos de cargo, sem vírgulas
        return True
    capitalizadas = sum(1 for p in palavras if p[:1].isupper())
    return capitalizadas / len(palavras) > 0.7 and bloco.count(".") <= 2 and "," in bloco


def compactar_espacado(bloco: str) -> str:
    """Ajuste: títulos dos PDFs de 2000-2003 saem com letras espaçadas ("P r i c e s",
    "I n a t t e n d a n c e :"). Junta as letras e, se o resultado bater com um título
    conhecido (comparado sem espaços), devolve o título conhecido."""
    toks = bloco.split()
    if len(toks) < 4 or sum(len(t) == 1 for t in toks) < 0.7 * len(toks):
        return bloco
    junto = "".join(toks)
    chave = re.sub(r"[^a-z]", "", junto.lower())
    for nome in SECOES_CONHECIDAS + ["in attendance", "summary", "members of the board",
                                     "department heads", "other participants", "acronyms"]:
        if chave == re.sub(r"[^a-z]", "", nome):
            return nome[:1].upper() + nome[1:] + (":" if junto.endswith(":") else "")
    return bloco                            # só troca quando reconhece um título


def separar_numero_paragrafo(bloco: str) -> tuple[int | None, str]:
    # Ajuste: aceita número colado no texto ("24.The following members..."), que aparece no HTML.
    m = re.match(r"^(\d{1,3})\.(?:\s+|(?=[A-Z]))(.*)$", bloco, re.S)
    if m:
        return int(m.group(1)), m.group(2)
    return None, bloco


# ------------------------------------------------------------------ sentenças e tokens

_MARCA = "\u0000"


def dividir_sentencas(texto: str) -> list[str]:
    t = texto
    for ab in ABREVIACOES:
        t = t.replace(ab, ab.replace(".", _MARCA))
    t = re.sub(r"(?<=\d)\.(?=\d)", _MARCA, t)             # 3.75
    t = re.sub(r"\b([A-Z])\.(?=\s?[A-Z]\.)", r"\1" + _MARCA, t)  # iniciais/siglas
    # Ajuste: marcadores de item ("a. Inflation...", "b) Projections...") abrem sentença nova
    # e o ponto do marcador não encerra sentença.
    t = re.sub(r"(?:(?<=^)|(?<=\s))([a-h])\.(?=\s+[A-Z])", r"\1" + _MARCA, t)
    partes = re.split(r"(?<=[\.\?\!])[\"')\]]*\s+(?=[a-h][\)\u0000]\s)|"
                      r"(?<=[\.\?\!])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9])", t)
    saida = []
    for p in partes:
        p = p.replace(_MARCA, ".").strip()
        # Ponto e vírgula separa cláusulas, não sentenças: mantém junto (contexto para o tom).
        if p:
            saida.append(p)
    return saida


RE_TOKEN = re.compile(r"[a-z]+(?:[-'][a-z]+)*|\d+(?:[\.,]\d+)*%?")


def tokenizar(sentenca: str) -> list[str]:
    toks = []
    for tk in RE_TOKEN.findall(sentenca.lower()):
        if tk[0].isdigit():
            toks.append("<num>")
        elif tk not in STOPWORDS_EN and len(tk) > 1:
            toks.append(tk)
    return toks


# ------------------------------------------------------------------ pipeline por ata

def carregar_registro(caminho_json: Path) -> dict:
    with open(caminho_json, encoding="utf-8") as f:
        reg = json.load(f)
    det = reg.get("detalhe", reg)
    itens = det.get("conteudo", det) if isinstance(det, dict) else det
    item = itens[0] if isinstance(itens, list) and itens else (itens if isinstance(itens, dict) else {})
    lista = reg.get("item_lista", {}) or {}
    def campo(*nomes):
        for n in nomes:
            for fonte in (item, lista):
                if isinstance(fonte, dict) and fonte.get(n) not in (None, ""):
                    return fonte[n]
        return None
    return {
        "nro_reuniao": int(reg.get("nro_reuniao") or campo("nroReuniao")),
        # Nomes em português (API copom/atas) e em inglês (API copomminutes). Na API em inglês,
        # DataReferencia vem em UTC ("2026-08-05T03:00:00Z" = 05/08 em Brasília), então os
        # 10 primeiros caracteres já dão a data local; "data" é a publicação.
        "data_reuniao": str(campo("dataReferencia", "DataReferencia") or "")[:10],
        "data_publicacao": str(campo("dataPublicacao", "data") or "")[:10],
        "titulo": campo("titulo", "Titulo") or "",
        "html": campo("textoAta", "textoMinutes", "OutrasInformacoes", "texto", "text") or "",
    }


def limpar_ata(caminho_json: Path, pasta_pdf: Path) -> tuple[dict, list[dict], list[dict]]:
    reg = carregar_registro(caminho_json)
    nro = reg["nro_reuniao"]
    html = reg.pop("html")
    pdf = pasta_pdf / f"ata_{nro:03d}.pdf"
    alertas = []

    if len(html) >= MIN_CHARS_HTML:
        blocos, fonte = extrair_html(html), "html"
    elif pdf.exists():
        blocos, fonte = extrair_pdf(pdf), "pdf"
        if html:
            alertas.append("html_curto_usou_pdf")
    else:
        blocos, fonte = extrair_html(html) if html else [], "html" if html else "nenhuma"
        alertas.append("sem_texto_e_sem_pdf")

    paragrafos, sentencas = [], []
    secao, n_boiler, ordem = "(sem seção)", 0, 0
    descartando = fim_da_ata = False        # dentro de sumário / presença / notas de rodapé
    titulo_aberto = False                   # último título terminou no meio ("... and")
    for bloco in blocos:
        titulo_pdf = bloco.startswith(MARCA_TITULO)
        b = limpar_espacos(corrigir_colagens(remover_marcas_rodape(normalizar_unicode(bloco.lstrip(MARCA_TITULO)))))
        b = compactar_espacado(b)
        if not b or (titulo_pdf and len(b) < 3):
            continue
        curto = len(b.split()) <= 15 and not b.endswith(".")
        if curto and RE_SECAO_DESCARTE.match(b):
            descartando = True
            # Rodapé e informações da reunião vão até o fim: não há prosa de política depois.
            fim_da_ata = bool(re.match(r"^(footnotes?|meeting information)\b", b, re.I))
            n_boiler += 1
            continue
        nova = detectar_secao(b)
        if not nova and titulo_pdf and curto and not eh_boilerplate(b) and re.search(r"[a-z]{3}", b):
            nova = b                        # linha em negrito no PDF = título de seção
        # Ajuste: título partido em dois blocos ("Aggregate supply and d" + "demand";
        # "Update of the Economic Outlook and" + "Copom's Baseline Scenario") é emendado.
        if titulo_aberto and curto and len(b.split()) <= 6 and not descartando:
            secao = (secao[:-1] if secao.endswith("d") and b.startswith("d") and not secao.endswith(" and") else secao + " ") + b
            titulo_aberto = False
            continue
        titulo_aberto = False
        if nova and not (fim_da_ata and descartando):
            titulo_aberto = bool(re.search(r"(\b(and|of|the|on|about)| [a-z])$", nova))
            # Ajuste: algumas atas em HTML (ex.: 232) não trazem o título "A)"; os parágrafos
            # numerados antes do "B)" recebem o nome da seção A, marcado como ausente na fonte.
            if re.match(r"^\(?B[\)\.]", b) and secao == "(sem seção)":
                for par in paragrafos:
                    if par["secao"] == "(sem seção)" and par["num_paragrafo"] is not None:
                        par["secao"] = "Update of economic outlook (título ausente na fonte)"
                for sen in sentencas:
                    if sen["secao"] == "(sem seção)" and sen["num_paragrafo"] is not None:
                        sen["secao"] = "Update of economic outlook (título ausente na fonte)"
            secao, descartando = nova, False
            continue
        if descartando:
            # Nas atas antigas, depois da lista de presença vem uma frase de abertura sem título.
            palavras = b.split()
            maiusculas = sum(p[:1].isupper() for p in palavras) / max(1, len(palavras))
            prosa = (len(palavras) >= 12 and re.search(r"[\.\?\!]$", b) and maiusculas < 0.4
                     and not eh_lista_de_nomes(b))
            if not prosa or fim_da_ata:
                n_boiler += 1
                continue
            descartando = False
        if eh_boilerplate(b) or eh_lista_de_nomes(b):
            n_boiler += 1
            continue
        if len(b.split()) <= 8 and not re.search(r"[\.\?\!:;]\"?$", b):
            n_boiler += 1                   # ajuste: fragmento solto (resto de cabeçalho/título)
            continue
        num, corpo = separar_numero_paragrafo(b)
        corpo = corpo.replace("\n", " ")
        ordem += 1
        id_par = f"{nro:03d}-{ordem:03d}"
        politica = any(s in secao.lower() for s in SECOES_POLITICA)
        paragrafos.append({"id_paragrafo": id_par, "nro_reuniao": nro, "secao": secao,
                           "secao_politica": politica, "num_paragrafo": num,
                           "ordem": ordem, "texto": corpo, "n_palavras": len(corpo.split())})
        for k, s in enumerate(dividir_sentencas(corpo), 1):
            toks = tokenizar(s)
            n_pal = len(s.split())
            sentencas.append({
                "id_sentenca": f"{id_par}-{k:02d}", "id_paragrafo": id_par, "nro_reuniao": nro,
                "data_reuniao": reg["data_reuniao"], "secao": secao, "secao_politica": politica,
                "num_paragrafo": num, "ordem_no_paragrafo": k, "texto": s,
                "tokens": " ".join(toks), "n_palavras": n_pal, "n_tokens": len(toks),
                "curta": n_pal < MIN_TOKENS_SENTENCA,
                "tem_numero": bool(re.search(r"\d", s)),
            })

    n_palavras = sum(p["n_palavras"] for p in paragrafos)
    if n_palavras < MIN_PALAVRAS_DOC:
        alertas.append("poucas_palavras")
    if not any(p["secao"] != "(sem seção)" for p in paragrafos):
        alertas.append("sem_secoes_detectadas")
    doc = {**reg, "fonte_texto": fonte, "n_paragrafos": len(paragrafos),
           "n_sentencas": len(sentencas), "n_sentencas_curtas": sum(s["curta"] for s in sentencas),
           "n_palavras": n_palavras, "n_blocos_descartados": n_boiler,
           "secoes": " | ".join(dict.fromkeys(p["secao"] for p in paragrafos)),
           "alertas": ";".join(alertas)}
    return doc, paragrafos, sentencas


# ------------------------------------------------------------------ main

def gravar(df, pasta: Path, nome: str):
    df.to_csv(pasta / f"{nome}.csv", index=False, encoding="utf-8-sig")
    try:
        df.to_parquet(pasta / f"{nome}.parquet", index=False)
    except Exception:
        pass  # pyarrow não instalado: fica só o CSV


def relatorio(docs, sents, pasta: Path):
    linhas = [f"# Relatório de qualidade da limpeza", "",
              f"Gerado em {datetime.now():%d/%m/%Y %H:%M}.", "",
              f"- Atas processadas: {len(docs)}",
              f"- Fonte do texto: {docs['fonte_texto'].value_counts().to_dict()}",
              f"- Parágrafos: {int(docs['n_paragrafos'].sum())} | Sentenças: {len(sents)} "
              f"(curtas: {int(sents['curta'].sum()) if len(sents) else 0})",
              f"- Palavras por ata: mediana {int(docs['n_palavras'].median()) if len(docs) else 0}, "
              f"mín {int(docs['n_palavras'].min()) if len(docs) else 0}, máx {int(docs['n_palavras'].max()) if len(docs) else 0}",
              "", "## Atas para conferir à mão", ""]
    susp = docs[docs["alertas"] != ""]
    if len(susp):
        linhas.append("| Reunião | Data | Fonte | Palavras | Alertas |")
        linhas.append("|---|---|---|---|---|")
        for _, r in susp.iterrows():
            linhas.append(f"| {r.nro_reuniao} | {r.data_reuniao} | {r.fonte_texto} | {r.n_palavras} | {r.alertas} |")
    else:
        linhas.append("Nenhuma.")
    linhas += ["", "## Seções encontradas (nº de atas)", ""]
    cont = Counter(s for lst in docs["secoes"] for s in lst.split(" | ") if s)
    for s, n in cont.most_common(40):
        linhas.append(f"- {s}: {n}")
    (pasta / "relatorio_qualidade.md").write_text("\n".join(linhas), encoding="utf-8")


def main(argv=None) -> int:
    import pandas as pd
    p = argparse.ArgumentParser(description="Limpa as atas do Copom para análise de tom e sentimento.")
    p.add_argument("--entrada", type=Path, default=ENTRADA_PADRAO)
    p.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    p.add_argument("--so", type=int, nargs="*", help="processar só estas reuniões (teste)")
    args = p.parse_args(argv)
    for fluxo in (sys.stdout, sys.stderr):  # ajuste: o log sai no stderr (acentos no Windows)
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    arquivos = sorted((args.entrada / "json").glob("ata_*.json"))
    if args.so:
        arquivos = [a for a in arquivos if int(a.stem.split("_")[1]) in set(args.so)]
    if not arquivos:
        log.error("Nenhum ata_*.json em %s", args.entrada / "json")
        return 1
    args.saida.mkdir(parents=True, exist_ok=True)

    docs, pars, sents = [], [], []
    for arq in arquivos:
        try:
            d, ps, ss = limpar_ata(arq, args.entrada / "pdf")
            docs.append(d); pars += ps; sents += ss
            log.info("Reunião %s: %s, %d parágrafos, %d sentenças %s", d["nro_reuniao"],
                     d["fonte_texto"], d["n_paragrafos"], d["n_sentencas"],
                     f"[{d['alertas']}]" if d["alertas"] else "")
        except Exception as e:
            log.error("Falhou em %s: %s", arq.name, e)
            docs.append({"nro_reuniao": arq.stem, "alertas": f"erro: {e}", "fonte_texto": "erro",
                         "n_paragrafos": 0, "n_sentencas": 0, "n_palavras": 0, "secoes": "",
                         "data_reuniao": ""})

    D = pd.DataFrame(docs).sort_values("nro_reuniao", key=lambda s: s.astype(str).str.zfill(4))
    P, S = pd.DataFrame(pars), pd.DataFrame(sents)
    gravar(D, args.saida, "documentos"); gravar(P, args.saida, "paragrafos"); gravar(S, args.saida, "sentencas")
    relatorio(D, S, args.saida)
    log.info("Pronto: %d atas, %d parágrafos, %d sentenças em %s", len(D), len(P), len(S), args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
