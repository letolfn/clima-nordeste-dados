"""Funções usadas por todas as fontes: internet, datas, arquivos e distância."""
import datetime as dt
import json
import math
import os
import re
import ssl
import time
import unicodedata
import urllib.error
import urllib.request

BRT = dt.timezone(dt.timedelta(hours=-3))
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# O INMET recusa os nomes padrão de bibliotecas; um nome próprio e honesto é aceito.
AGENTE = "coletor-dados-publicos/1.0"


class Falha(Exception):
    """Erro esperado de uma fonte (fora do ar, resposta estranha...)."""


def agora():
    return dt.datetime.now(BRT)


def iso(d):
    return d.astimezone(BRT).isoformat(timespec="minutes")


def de_iso(s):
    return dt.datetime.fromisoformat(s)


def sem_segredos(texto):
    """Nunca deixa um token aparecer em log, status.json ou Issue."""
    texto = str(texto)
    for nome in ("INMET_TOKEN", "GEMINI_API_KEY"):
        v = os.environ.get(nome, "").strip()
        if v:
            texto = texto.replace(v, "***")
    return texto


def baixar(url, tentativas=3, espera=30, dados=None, cabecalhos=None, vazio_em=()):
    """Baixa uma URL. Devolve bytes, ou None se o código estiver em `vazio_em`."""
    erro = ""
    for n in range(tentativas):
        if n:
            time.sleep(2 * n)
        try:
            h = {"User-Agent": AGENTE, "Accept": "*/*"}
            h.update(cabecalhos or {})
            with urllib.request.urlopen(
                urllib.request.Request(url, data=dados, headers=h), timeout=espera
            ) as r:
                if r.status in vazio_em:
                    return None
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in vazio_em:
                return None
            erro = "HTTP %d" % e.code
            if e.code in (400, 401, 403, 404):
                break
        except (urllib.error.URLError, OSError, ssl.SSLError) as e:
            erro = "sem conexão (%s)" % type(getattr(e, "reason", e)).__name__
        except Exception as e:  # resposta cortada no meio etc.
            erro = type(e).__name__
    host = url.split("/")[2]
    raise Falha(sem_segredos("%s: %s" % (host, erro)))


def baixar_json(url, **k):
    b = baixar(url, **k)
    if b is None:
        return None
    try:
        return json.loads(b.decode("utf-8"))
    except ValueError:
        raise Falha("%s: a resposta não é JSON" % url.split("/")[2])


def ler(caminho, padrao=None):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return padrao


def gravar(caminho, obj):
    """Grava JSON compacto. Troca o arquivo de uma vez, para nunca ficar pela metade."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, caminho)


def km(lat1, lon1, lat2, lon2):
    p = math.radians
    a = (
        math.sin(p(lat2 - lat1) / 2) ** 2
        + math.cos(p(lat1)) * math.cos(p(lat2)) * math.sin(p(lon2 - lon1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(a))


def chave(texto):
    """'São João do Piauí' -> 'SAO JOAO DO PIAUI' (para comparar nomes)."""
    s = unicodedata.normalize("NFD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z0-9 ]", " ", s.upper().replace("'", "")).split())


def numero(v):
    """Converte para número; devolve None se não houver valor."""
    try:
        n = float(str(v).replace(",", "."))
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def mm(v):
    """Arredonda milímetros: 12.0 vira 12, 3.46 vira 3.5."""
    if v is None:
        return None
    v = round(v, 1)
    return int(v) if v == int(v) else v


def carregar_cidades():
    """Cidades dos estados que estão na lista de estados.json."""
    ufs = ler(os.path.join(RAIZ, "estados.json"))
    base = ler(os.path.join(RAIZ, "base", "cidades.json"))
    out = []
    for uf in ufs:
        if uf not in base:
            raise ValueError("Estado desconhecido em estados.json: %s" % uf)
        for ibge, nome, lat, lon in base[uf]["cidades"]:
            out.append(
                {"ibge": ibge, "nome": nome, "lat": lat, "lon": lon, "uf": uf, "pasta": base[uf]["pasta"]}
            )
    return out
