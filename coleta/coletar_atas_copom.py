"""
Coletor das atas do Copom (Banco Central do Brasil) via API pública do site do BCB.

Fase 1 do projeto "Taxonomia da comunicação de bancos centrais".

Endpoints (documentados em dadosabertos.bcb.gov.br, conjunto "Documentos do Copom"):
  - Lista de atas:    https://www.bcb.gov.br/api/servico/sitebcb/copom/atas?quantidade=N
  - Detalhe de uma:   https://www.bcb.gov.br/api/servico/sitebcb/copom/atas_detalhes?nro_reuniao=N

Atas em inglês (--idioma en; não estão no copom.yaml, são os endpoints usados pela página
https://www.bcb.gov.br/en/publications/copomminutes):
  - Lista:            https://www.bcb.gov.br/api/servico/sitebcb/copomminutes/ultimas?quantidade=N&filtro=
  - Detalhe de uma:   https://www.bcb.gov.br/api/servico/sitebcb/copomminutes/principal?filtro=IdentificadorUrl eq 'DDMMAAAA'
    (DDMMAAAA é o fim do campo LinkPagina da lista; o número da reunião sai do Titulo,
     ex.: "280th Meeting - August 4-5, 2026"; o HTML da ata vem no campo OutrasInformacoes
     e o PDF no campo Url)

Como funciona
  1. Baixa a lista de todas as atas e salva em  <saida>/lista_atas.json
  2. Para cada reunião ainda não coletada, baixa o detalhe (JSON bruto, com o texto da ata)
     e salva em  <saida>/json/ata_<nro>.json  (e o PDF, se pedido com --pdf).
  3. A cada --intervalo atas (padrão 10) grava o checkpoint  <saida>/checkpoint.json
     com as reuniões concluídas e as que deram erro.
  4. Se o programa cair (luz, Ctrl+C, erro de rede), ao rodar de novo ele lê o checkpoint
     e também os arquivos já salvos, e continua de onde parou.

Uso
  python coletar_atas_copom.py                    # coleta tudo, checkpoint a cada 10
  python coletar_atas_copom.py --limite 5         # teste rápido: só 5 atas
  python coletar_atas_copom.py --pdf              # também baixa os PDFs
  python coletar_atas_copom.py --refazer-erros    # tenta de novo as que falharam
  python coletar_atas_copom.py --do-zero          # ignora o checkpoint (não apaga arquivos)
  python coletar_atas_copom.py --idioma en --pdf  # atas em inglês -> dados/brutos/bcb/minutes_copom

Requer: Python 3.9+ e o pacote requests  (pip install requests)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

BASE_URL = os.environ.get("BCB_BASE_URL", "https://www.bcb.gov.br")
URL_LISTA = BASE_URL + "/api/servico/sitebcb/copom/atas"
URL_DETALHE = BASE_URL + "/api/servico/sitebcb/copom/atas_detalhes"

URL_LISTA_EN = BASE_URL + "/api/servico/sitebcb/copomminutes/ultimas"
URL_DETALHE_EN = BASE_URL + "/api/servico/sitebcb/copomminutes/principal"

PASTA_PADRAO = Path(__file__).resolve().parent.parent / "dados" / "brutos" / "bcb" / "atas_copom"
PASTA_PADRAO_EN = Path(__file__).resolve().parent.parent / "dados" / "brutos" / "bcb" / "minutes_copom"

# Nomes possíveis dos campos (a API não documenta os nomes; aceitamos variações).
CAMPOS_NRO = ("nroReuniao", "nro_reuniao", "numeroReuniao", "NumeroReuniao", "nroreuniao")
CAMPOS_DATA = ("dataReferencia", "dataPublicacao", "data", "DataReferencia")
CAMPOS_PDF = ("urlPdfAta", "linkPdf", "url", "urlPdf", "Url")
CAMPOS_TEXTO = ("textoAta", "OutrasInformacoes")

log = logging.getLogger("coleta_copom")


# ---------------------------------------------------------------- utilidades

def gravar_json_atomico(caminho: Path, dados) -> None:
    """Grava primeiro num .tmp e depois renomeia: o arquivo nunca fica pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(caminho.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, caminho)


def ler_json(caminho: Path, padrao=None):
    if not caminho.exists():
        return padrao
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.warning("Não consegui ler %s (%s); usando valor padrão.", caminho, e)
        return padrao


def primeiro_campo(registro: dict, nomes) -> object:
    for n in nomes:
        if n in registro and registro[n] not in (None, ""):
            return registro[n]
    return None


def extrair_itens(resposta) -> list[dict]:
    """A API costuma responder {"conteudo": [...]}; aceitamos também uma lista direta."""
    if isinstance(resposta, list):
        return resposta
    if isinstance(resposta, dict):
        for chave in ("conteudo", "Conteudo", "value", "items", "dados"):
            if isinstance(resposta.get(chave), list):
                return resposta[chave]
    raise ValueError(f"Formato de resposta inesperado: {str(resposta)[:300]}")


# ---------------------------------------------------------------- rede

class ClienteBCB:
    def __init__(self, pausa: float = 1.0, tentativas: int = 5, timeout: float = 60):
        self.sessao = requests.Session()
        self.sessao.headers.update({
            "User-Agent": "Mozilla/5.0 (pesquisa academica; coleta de atas do Copom)",
            "Accept": "application/json, text/plain, */*",
        })
        self.pausa = pausa
        self.tentativas = tentativas
        self.timeout = timeout

    def get(self, url: str, params: dict | None = None, binario: bool = False):
        espera = 2.0
        for tentativa in range(1, self.tentativas + 1):
            try:
                r = self.sessao.get(url, params=params, timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
                r.raise_for_status()
                time.sleep(self.pausa)  # educação com o servidor
                return r.content if binario else r.json()
            except (requests.RequestException, ValueError) as e:
                if tentativa == self.tentativas:
                    raise
                log.warning("Falha em %s (tentativa %d/%d): %s. Nova tentativa em %.0fs.",
                            url, tentativa, self.tentativas, e, espera)
                time.sleep(espera)
                espera = min(espera * 2, 60)


# ---------------------------------------------------------------- checkpoint

class Checkpoint:
    def __init__(self, caminho: Path, do_zero: bool = False):
        self.caminho = caminho
        estado = {} if do_zero else ler_json(caminho, {}) or {}
        self.concluidas: set[int] = set(estado.get("concluidas", []))
        self.erros: dict[str, str] = dict(estado.get("erros", {}))
        self.criado_em = estado.get("criado_em", datetime.now().isoformat(timespec="seconds"))

    def marcar_ok(self, nro: int):
        self.concluidas.add(nro)
        self.erros.pop(str(nro), None)

    def marcar_erro(self, nro: int, msg: str):
        self.erros[str(nro)] = msg

    def salvar(self):
        gravar_json_atomico(self.caminho, {
            "criado_em": self.criado_em,
            "atualizado_em": datetime.now().isoformat(timespec="seconds"),
            "total_concluidas": len(self.concluidas),
            "concluidas": sorted(self.concluidas),
            "erros": self.erros,
        })
        log.info("Checkpoint salvo: %d atas concluídas, %d com erro.",
                 len(self.concluidas), len(self.erros))


# ---------------------------------------------------------------- coleta

def conteudo_detalhe(detalhe) -> dict:
    """O detalhe vem como {"conteudo": {...}} (ou lista com um item)."""
    c = detalhe.get("conteudo") if isinstance(detalhe, dict) else None
    if isinstance(c, list):
        c = c[0] if c else None
    return c if isinstance(c, dict) else {}


def baixar_pdfs_faltantes(cliente: ClienteBCB, pasta: Path, intervalo: int) -> tuple[int, int]:
    """Baixa o PDF das atas já coletadas que ainda não têm PDF salvo.

    Necessário porque algumas atas (ex.: 200 a 231, 2016-2020) vêm com textoAta vazio
    na API e só existem em PDF. Cada JSON é atualizado com o campo "pdf" logo após o
    download, então esta etapa também retoma de onde parou.
    """
    pasta_pdf = pasta / "pdf"
    ok = falhas = 0
    pendentes = []
    for arq in sorted((pasta / "json").glob("ata_*.json")):
        reg = ler_json(arq)
        if not reg or reg.get("pdf"):
            continue
        url_pdf = primeiro_campo(conteudo_detalhe(reg.get("detalhe")), CAMPOS_PDF)
        if url_pdf:
            pendentes.append((arq, reg, str(url_pdf)))
    log.info("PDFs a baixar: %d", len(pendentes))
    for i, (arq, reg, url_pdf) in enumerate(pendentes, 1):
        nro = reg["nro_reuniao"]
        if url_pdf.startswith("/"):
            url_pdf = BASE_URL + url_pdf
        try:
            conteudo = cliente.get(url_pdf, binario=True)
            if not conteudo.startswith(b"%PDF"):
                raise ValueError("resposta não é um PDF")
            pasta_pdf.mkdir(parents=True, exist_ok=True)
            destino = pasta_pdf / f"ata_{nro:03d}.pdf"
            tmp = destino.with_suffix(".pdf.tmp")
            tmp.write_bytes(conteudo)
            os.replace(tmp, destino)
            reg["pdf"] = f"pdf/ata_{nro:03d}.pdf"
            gravar_json_atomico(arq, reg)
            ok += 1
            log.info("[PDF %d/%d] Reunião %d ok (%d KB).", i, len(pendentes), nro, len(conteudo) // 1024)
        except Exception as e:
            falhas += 1
            log.error("[PDF %d/%d] Reunião %d falhou: %s", i, len(pendentes), nro, e)
    return ok, falhas


def nro_do_item(item: dict, idioma: str):
    """Número da reunião. Em inglês a lista não tem o campo: sai do título ("280th Meeting...",
    "45th Copom minutes"). Itens sem número (ex.: "Changes in Copom meetings") são ignorados."""
    if idioma == "en":
        m = re.match(r"\s*(\d+)", str(item.get("Titulo") or ""))
        return int(m.group(1)) if m else None
    return primeiro_campo(item, CAMPOS_NRO)


def baixar_detalhe(cliente: ClienteBCB, nro: int, item: dict, idioma: str) -> tuple[dict, str]:
    if idioma == "en":
        ident = str(item.get("LinkPagina") or "").rstrip("/").split("/")[-1]
        params = {"filtro": f"IdentificadorUrl eq '{ident}'"}
        detalhe = cliente.get(URL_DETALHE_EN, params=params)
        c = conteudo_detalhe(detalhe)
        if nro_do_item(c, "en") != nro:
            raise ValueError(f"detalhe de {ident} não corresponde à reunião {nro}: {c.get('Titulo')!r}")
        return detalhe, requests.Request("GET", URL_DETALHE_EN, params=params).prepare().url
    detalhe = cliente.get(URL_DETALHE, params={"nro_reuniao": nro})
    return detalhe, f"{URL_DETALHE}?nro_reuniao={nro}"


def baixar_lista(cliente: ClienteBCB, pasta: Path, quantidade: int, idioma: str = "pt") -> list[dict]:
    log.info("Baixando a lista de atas...")
    if idioma == "en":
        resposta = cliente.get(URL_LISTA_EN, params={"quantidade": quantidade, "filtro": ""})
    else:
        resposta = cliente.get(URL_LISTA, params={"quantidade": quantidade})
    itens = extrair_itens(resposta)
    gravar_json_atomico(pasta / "lista_atas.json", resposta)
    log.info("A lista tem %d atas.", len(itens))
    return itens


def coletar(args) -> int:
    pasta: Path = args.saida
    pasta_json = pasta / "json"
    pasta_pdf = pasta / "pdf"
    pasta_json.mkdir(parents=True, exist_ok=True)

    cliente = ClienteBCB(pausa=args.pausa)
    ck = Checkpoint(pasta / "checkpoint.json", do_zero=args.do_zero)

    # Reconcilia com os arquivos já existentes (caso tenha caído entre dois checkpoints).
    for arq in pasta_json.glob("ata_*.json"):
        try:
            ck.marcar_ok(int(arq.stem.split("_")[1]))
        except (IndexError, ValueError):
            pass

    itens = baixar_lista(cliente, pasta, args.quantidade, args.idioma)
    reunioes = []
    for item in itens:
        nro = nro_do_item(item, args.idioma)
        if nro is None:
            log.warning("Item sem número de reunião, ignorado: %s", str(item)[:200])
            continue
        reunioes.append((int(nro), item))
    reunioes.sort(key=lambda x: x[0])  # da mais antiga para a mais recente

    pendentes = [(n, it) for n, it in reunioes
                 if n not in ck.concluidas and (args.refazer_erros or str(n) not in ck.erros)]
    if args.limite:
        pendentes = pendentes[: args.limite]
    log.info("Já coletadas: %d | pendentes nesta rodada: %d | com erro (puladas): %d",
             len(ck.concluidas), len(pendentes),
             0 if args.refazer_erros else len(ck.erros))

    desde_checkpoint = 0
    try:
        for i, (nro, item) in enumerate(pendentes, 1):
            try:
                detalhe, url_detalhe = baixar_detalhe(cliente, nro, item, args.idioma)
                registro = {
                    "nro_reuniao": nro,
                    "coletado_em": datetime.now().isoformat(timespec="seconds"),
                    "url": url_detalhe,
                    "item_lista": item,
                    "detalhe": detalhe,
                }
                if args.pdf:
                    # O link do PDF vem no detalhe (campo urlPdfAta), não na lista.
                    url_pdf = primeiro_campo(conteudo_detalhe(detalhe), CAMPOS_PDF) \
                        or primeiro_campo(item, CAMPOS_PDF)
                    if url_pdf:
                        if str(url_pdf).startswith("/"):
                            url_pdf = BASE_URL + str(url_pdf)
                        conteudo = cliente.get(str(url_pdf), binario=True)
                        pasta_pdf.mkdir(parents=True, exist_ok=True)
                        (pasta_pdf / f"ata_{nro:03d}.pdf").write_bytes(conteudo)
                        registro["pdf"] = f"pdf/ata_{nro:03d}.pdf"
                gravar_json_atomico(pasta_json / f"ata_{nro:03d}.json", registro)
                ck.marcar_ok(nro)
                log.info("[%d/%d] Reunião %d (%s) ok.", i, len(pendentes), nro,
                         primeiro_campo(item, CAMPOS_DATA) or "sem data")
            except Exception as e:  # registra e segue para a próxima
                ck.marcar_erro(nro, f"{type(e).__name__}: {e}")
                log.error("[%d/%d] Reunião %d falhou: %s", i, len(pendentes), nro, e)

            desde_checkpoint += 1
            if desde_checkpoint >= args.intervalo:
                ck.salvar()
                desde_checkpoint = 0
    except KeyboardInterrupt:
        log.warning("Interrompido pelo usuário. Salvando o progresso...")
        ck.salvar()
        return 130
    ck.salvar()

    if args.pdf:  # inclui as atas coletadas em rodadas anteriores sem --pdf
        _, falhas_pdf = baixar_pdfs_faltantes(cliente, pasta, args.intervalo)
    else:
        falhas_pdf = 0

    # Aviso: atas cujo texto não veio na API (só existem em PDF).
    sem_texto = []
    for arq in sorted(pasta_json.glob("ata_*.json")):
        reg = ler_json(arq) or {}
        if not str(primeiro_campo(conteudo_detalhe(reg.get("detalhe")), CAMPOS_TEXTO) or "").strip():
            sem_texto.append((reg.get("nro_reuniao"), bool(reg.get("pdf"))))
    if sem_texto:
        sem_pdf = [n for n, tem_pdf in sem_texto if not tem_pdf]
        log.warning("%d atas sem textoAta na API (reuniões %s a %s). Sem PDF salvo: %d%s",
                    len(sem_texto), sem_texto[0][0], sem_texto[-1][0], len(sem_pdf),
                    " -> rode de novo com --pdf" if sem_pdf else ".")

    log.info("Fim. Total coletado: %d de %d atas. Erros: %d.",
             len(ck.concluidas), len(reunioes), len(ck.erros))
    return 0 if not (ck.erros or falhas_pdf) else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Coleta as atas do Copom via API do BCB, com checkpoint e retomada.")
    p.add_argument("--idioma", choices=("pt", "en"), default="pt",
                   help="pt = atas em português (padrão); en = Copom minutes em inglês")
    p.add_argument("--saida", type=Path, default=None,
                   help="pasta onde salvar (padrão: ../dados/brutos/bcb/atas_copom; com --idioma en, ../dados/brutos/bcb/minutes_copom)")
    p.add_argument("--intervalo", type=int, default=10, help="salvar checkpoint a cada N atas (padrão 10)")
    p.add_argument("--quantidade", type=int, default=1000, help="quantas atas pedir na lista (padrão 1000 = todas)")
    p.add_argument("--limite", type=int, default=0, help="coletar no máximo N atas nesta rodada (teste)")
    p.add_argument("--pausa", type=float, default=1.0, help="segundos de pausa entre requisições")
    p.add_argument("--pdf", action="store_true", help="baixar também os PDFs (inclusive das atas já coletadas)")
    p.add_argument("--refazer-erros", action="store_true", help="tentar de novo as atas que deram erro")
    p.add_argument("--do-zero", action="store_true", help="ignorar o checkpoint (os arquivos existentes continuam valendo)")
    args = p.parse_args(argv)
    if args.saida is None:
        args.saida = PASTA_PADRAO_EN if args.idioma == "en" else PASTA_PADRAO

    args.saida.mkdir(parents=True, exist_ok=True)
    try:  # no Windows o console usa cp1252 e estraga os acentos do log
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(args.saida / "coleta.log", encoding="utf-8")],
    )
    return coletar(args)


if __name__ == "__main__":
    sys.exit(main())
