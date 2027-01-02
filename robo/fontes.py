"""Uma função por fonte. Cada uma baixa, confere e guarda em `estado/`.

Regra de ouro: se algo der errado, a função levanta Falha ANTES de gravar,
e o último dado bom continua no lugar.
"""
import base64
import csv
import datetime as dt
import io
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import grib
from .util import RAIZ, Falha, agora, baixar, baixar_json, chave, gravar, iso, km, ler, mm, numero

PREVMET = "https://apiprevmet3.inmet.gov.br"
APITEMPO = "https://apitempo.inmet.gov.br"
QUEIMADAS = "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/diario/Brasil"
MERGE = "https://ftp.cptec.inpe.br/modelos/tempo/MERGE/GPM/DAILY"
SAR = "https://www.ana.gov.br/sar/restportal/api/retornaMedicoes"

RAIO_QUEIMADAS_KM = 50
RAIO_ESTACAO_KM = 30
LIMITE_PREVISAO_S = 60 * 60  # com o INMET lento, guarda o que já veio e segue com as outras fontes
CHUVA = re.compile(r"chuv|pancada|trovoada|tempestade|temporal|garoa", re.I)


# ---------- INMET: previsão ----------
def _inteiro(v):
    n = numero(v)
    return None if n is None else int(round(n))


def ler_previsao(bruto, ibge):
    """Transforma a resposta de 225 KB do INMET em poucos bytes. Devolve (dias, icones)."""
    dias, icones = [], {}
    for data, d in (bruto.get(ibge) or {}).items():
        turnos = {t: d[t] for t in ("manha", "tarde", "noite") if t in d}
        partes = list(turnos.values()) or [d]
        maxs = [x for x in (_inteiro(p.get("temp_max")) for p in partes) if x is not None]
        mins = [x for x in (_inteiro(p.get("temp_min")) for p in partes) if x is not None]
        if not maxs or not mins or not (-10 < min(mins) <= max(maxs) < 55):
            raise Falha("previsão com temperatura inválida")
        umin = [x for x in (_inteiro(p.get("umidade_min")) for p in partes) if x is not None]
        umax = [x for x in (_inteiro(p.get("umidade_max")) for p in partes) if x is not None]
        for p in partes:
            cod, png = str(p.get("cod_icone") or ""), str(p.get("icone") or "")
            if cod.isdigit() and png.startswith("data:image/png;base64,"):
                icones[cod] = png.split(",", 1)[1]
        geral = turnos.get("tarde") or partes[0]
        dia = {
            "data": dt.datetime.strptime(data, "%d/%m/%Y").date().isoformat(),
            "chuva": any(CHUVA.search(p.get("resumo") or "") for p in partes),
            "max": max(maxs),
            "min": min(mins),
            "umidade_min": min(umin) if umin else None,
            "umidade_max": max(umax) if umax else None,
            "tempo": geral.get("resumo"),
            "icone": geral.get("cod_icone"),
        }
        for t, p in turnos.items():
            dia[t] = {"tempo": p.get("resumo"), "icone": p.get("cod_icone")}
        dias.append(dia)
    if not dias:
        raise Falha("previsão vazia")
    return sorted(dias, key=lambda x: x["data"]), icones


def previsao(ctx):
    arq = ctx.estado("previsao.json")
    guardado = ler(arq, {})
    trava, novos, icones, erros = threading.Lock(), {}, {}, []
    parar, inicio, seguidos = threading.Event(), time.monotonic(), [0]

    def uma(c):
        if parar.is_set() or time.monotonic() - inicio > LIMITE_PREVISAO_S:
            return
        try:
            dias, ic = ler_previsao(baixar_json("%s/previsao/%s" % (PREVMET, c["ibge"])) or {}, c["ibge"])
            with trava:
                novos[c["ibge"]] = {"em": iso(agora()), "dias": dias}
                seguidos[0] = 0
                icones.update(ic)
        except Exception as e:
            with trava:
                erros.append("%s: %s" % (c["nome"], e if isinstance(e, Falha) else type(e).__name__))
                seguidos[0] += 1
                if seguidos[0] >= 10:
                    parar.set()  # o INMET está fora do ar: não insiste em todas as cidades

    with ThreadPoolExecutor(3) as ex:  # devagar, para não sobrecarregar o INMET
        list(ex.map(uma, ctx.cidades))
    if novos:
        guardado.update(novos)
        gravar(arq, guardado)
    for cod, b64 in icones.items():
        destino = ctx.site("icones/%s.png" % cod)
        if not os.path.exists(destino):
            try:
                png = base64.b64decode(b64)
            except ValueError:
                continue  # ícone corrompido não pode derrubar a previsão
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with open(destino, "wb") as f:
                f.write(png)
    if len(novos) < 0.95 * len(ctx.cidades):
        raise Falha("só %d de %d cidades responderam; ex.: %s" % (len(novos), len(ctx.cidades), erros[0] if erros else "demorou demais"))


# ---------- INMET: avisos ----------
def ler_avisos(bruto, codigos):
    if not isinstance(bruto, dict) or "hoje" not in bruto:
        raise Falha("avisos em formato inesperado")
    vistos = {}
    for a in (bruto.get("hoje") or []) + (bruto.get("futuro") or []):
        cidades = sorted(set((a.get("geocodes") or "").split(",")) & codigos)
        if not cidades or a.get("encerrado"):
            continue

        def lista(v):
            return v if isinstance(v, list) else [v] if v else []

        vistos[a["id"]] = {
            "id": a["id"],
            "evento": a["descricao"],
            "severidade": a["severidade"],
            "cor": a.get("aviso_cor"),
            "inicio": a["inicio"].replace(" ", "T") + "-03:00",
            "fim": a["fim"].replace(" ", "T") + "-03:00",
            "riscos": lista(a.get("riscos")),
            "instrucoes": lista(a.get("instrucoes")),
            "cidades": cidades,
        }
    return sorted(vistos.values(), key=lambda a: (a["inicio"], a["id"]))


def avisos(ctx):
    codigos = {c["ibge"] for c in ctx.cidades}
    gravar(ctx.estado("avisos.json"), ler_avisos(baixar_json(PREVMET + "/avisos/ativos"), codigos))


# ---------- INMET: estações (só com token) ----------
def resumir_estacao(leituras, agora_utc):
    """Soma a chuva por hora. Só aceita a soma se quase todas as horas existirem."""
    horas = {}
    for r in leituras or []:
        v = numero(r.get("CHUVA"))
        if v is None or v < 0:
            continue
        t = dt.datetime.strptime(r["DT_MEDICAO"] + str(r["HR_MEDICAO"]).zfill(4), "%Y-%m-%d%H%M")
        t = t.replace(tzinfo=dt.timezone.utc)
        if t <= agora_utc:
            horas[t] = v
    if not horas:
        return None
    ultima = max(horas)
    if agora_utc - ultima > dt.timedelta(hours=6):
        return None
    inicio_mes = agora_utc.astimezone(dt.timezone(dt.timedelta(hours=-3))).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    dia = [v for t, v in horas.items() if t > ultima - dt.timedelta(hours=24)]
    mes = [v for t, v in horas.items() if t > inicio_mes]
    esperadas = max(1, int((ultima - inicio_mes).total_seconds() // 3600))
    return {
        "ate": iso(ultima),
        "d24": mm(sum(dia)) if len(dia) >= 22 else None,
        "mes": mm(sum(mes)) if len(mes) >= 0.9 * esperadas else None,
    }


def estacoes(ctx):
    token = os.environ.get("INMET_TOKEN", "").strip()
    todas = baixar_json(APITEMPO + "/estacoes/T")
    perto = []
    for e in todas:
        if e.get("CD_SITUACAO") != "Operante":
            continue
        lat, lon = numero(e.get("VL_LATITUDE")), numero(e.get("VL_LONGITUDE"))
        if lat is None or lon is None:
            continue
        if any(km(lat, lon, c["lat"], c["lon"]) <= RAIO_ESTACAO_KM for c in ctx.cidades):
            perto.append((e["CD_ESTACAO"], e["DC_NOME"].title(), lat, lon))
    if not perto:
        raise Falha("nenhuma estação operando")
    hoje = agora()
    ini = (hoje.replace(day=1) - dt.timedelta(days=1)).date()
    fim = hoje.astimezone(dt.timezone.utc).date()
    out, erros = {}, []
    for cod, nome, lat, lon in perto:
        try:
            r = baixar_json("%s/token/estacao/%s/%s/%s/%s" % (APITEMPO, ini, fim, cod, token), vazio_em=(204,))
            s = resumir_estacao(r, hoje.astimezone(dt.timezone.utc))
            if s:
                out[cod] = dict(s, nome=nome, lat=lat, lon=lon)
        except Falha as e:
            erros.append(str(e))
    if not out:
        raise Falha("nenhuma estação devolveu dados (o token é válido?) %s" % (erros[:1] or ""))
    gravar(ctx.estado("estacoes.json"), out)


# ---------- INPE: chuva MERGE (satélite + pluviômetros), cobre todas as cidades ----------
def chuva(ctx):
    hoje = agora().date()
    ultimo_mes = hoje.replace(day=1) - dt.timedelta(days=1)
    codigos = {c["ibge"] for c in ctx.cidades}
    meses = {}
    for m in ((hoje - dt.timedelta(days=31)).replace(day=1), ultimo_mes, hoje):
        meses[m.strftime("%Y-%m")] = ler(ctx.estado("chuva/%s.json" % m.strftime("%Y-%m")), {})
    # desde o dia 1º do mês de 31 dias atrás: serve para o mês, para os 30 dias e para fechar o mês passado
    querer, d = [], (hoje - dt.timedelta(days=31)).replace(day=1)
    while d <= hoje:
        tem = meses[d.strftime("%Y-%m")].get("%02d" % d.day)
        # os 2 últimos dias são rebaixados porque o INPE ainda pode corrigi-los
        if not tem or not codigos <= set(tem) or (hoje - d).days < 2:
            querer.append(d)
        d += dt.timedelta(days=1)

    def um(d):
        try:
            b = baixar("%s/%s/MERGE_CPTEC_%s.grib2" % (MERGE, d.strftime("%Y/%m"), d.strftime("%Y%m%d")), vazio_em=(404,))
            if b is None:
                return d, None
            g = grib.primeira_mensagem(b)
            v = {c["ibge"]: round(max(0.0, g.em(c["lat"], c["lon"])), 1) for c in ctx.cidades}
            if max(v.values()) > 600:
                raise Falha("valor de chuva impossível")
            return d, v
        except (Falha, ValueError, IndexError) as e:
            return d, e

    erros = []
    with ThreadPoolExecutor(3) as ex:
        for d, v in ex.map(um, querer):
            if isinstance(v, dict):
                meses[d.strftime("%Y-%m")]["%02d" % d.day] = v
            elif v is not None:
                erros.append("%s: %s" % (d, v))
    ultimo = None
    for m, dias in meses.items():
        if dias:
            gravar(ctx.estado("chuva/%s.json" % m), dias)
            ultimo = max(ultimo or "", "%s-%s" % (m, max(dias)))
    if erros:
        raise Falha(erros[0])
    fechar_meses(ctx, hoje, codigos, meses, um)
    if not ultimo or (hoje - dt.date.fromisoformat(ultimo)).days > 2:
        raise Falha("o INPE não publica chuva nova desde %s" % ultimo)


def fechar_meses(ctx, hoje, codigos, diarios, um, por_vez=11):
    """Guarda o total de cada um dos 11 meses anteriores, para o gráfico do app.

    Só baixa muito na primeira vez ou quando entra um estado novo (uns 5 minutos).
    """
    arq = ctx.estado("chuva_meses.json")
    totais, baixados, d = ler(arq, {}), 0, hoje.replace(day=1)
    for _ in range(11):
        fim = d - dt.timedelta(days=1)
        d = fim.replace(day=1)
        m = d.strftime("%Y-%m")
        if codigos <= set(totais.get(m, {})) and (hoje - fim).days > 5:
            continue
        dias = dict(diarios.get(m, {}))
        faltam = [d + dt.timedelta(days=n) for n in range(fim.day)
                  if not codigos <= set(dias.get("%02d" % (n + 1), {}))]
        if faltam:
            if baixados >= por_vez or (hoje - fim).days <= 5:
                continue
            baixados += 1
            with ThreadPoolExecutor(3) as ex:
                for dia, v in ex.map(um, faltam):
                    if isinstance(v, dict):
                        dias["%02d" % dia.day] = v
        if len(dias) == fim.day and all(codigos <= set(v) for v in dias.values()):
            totais[m] = {c: round(sum(v[c] for v in dias.values()), 1) for c in codigos}
            gravar(arq, totais)
        else:
            print("  mês incompleto no INPE:", m, len(dias), "dias")


# ---------- INPE: queimadas ----------
def contar_queimadas(linhas, cidades, agora_utc):
    """Conta LOCAIS com fogo nas últimas 48 h.

    Vários satélites veem o mesmo fogo muitas vezes por dia. Por isso, detecções
    no mesmo quadrado de ~3 km contam uma vez só.
    """
    limite, locais = agora_utc - dt.timedelta(hours=48), set()
    for r in linhas:
        t = dt.datetime.strptime(r["data_hora_gmt"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        if t >= limite:
            locais.add((round(float(r["lat"]) / 0.03) * 0.03, round(float(r["lon"]) / 0.03) * 0.03))
    out = {}
    for c in cidades:
        out[c["ibge"]] = sum(
            1
            for la, lo in locais
            if abs(la - c["lat"]) < 0.5 and abs(lo - c["lon"]) < 0.5
            and km(la, lo, c["lat"], c["lon"]) <= RAIO_QUEIMADAS_KM
        )
    return out


def queimadas(ctx):
    hoje = agora().astimezone(dt.timezone.utc)
    linhas = []
    for n in (2, 1, 0):
        dia = (hoje - dt.timedelta(days=n)).strftime("%Y%m%d")
        # o arquivo de hoje pode ainda não existir logo depois da meia-noite
        b = baixar("%s/focos_diario_br_%s.csv" % (QUEIMADAS, dia), espera=60, vazio_em=(404,) if n == 0 else ())
        if b is None:
            continue
        novas = list(csv.DictReader(io.StringIO(b.decode("utf-8"))))
        if novas and not {"lat", "lon", "data_hora_gmt"} <= set(novas[0]):
            raise Falha("o INPE mudou as colunas do arquivo de queimadas")
        linhas += novas
    if not linhas:
        raise Falha("arquivos de queimadas vazios")
    gravar(ctx.estado("queimadas.json"), contar_queimadas(linhas, ctx.cidades, hoje))


# ---------- ANA: açudes ----------
def _titulo(s):
    s = re.sub(r"\s*\*+$", "", " ".join((s or "").split())).title()
    s = re.sub(r"\b(Ii|Iii|Iv|Vi)\b", lambda m: m.group().upper(), s)
    return re.sub(r"(?<= )(Do|Da|De|Dos|Das|E)(?= )", lambda m: m.group().lower(), s).replace("'D", "'d")


def ler_acudes(atual, antes, hoje, lugares):
    def data(x):
        return dt.datetime.strptime(x["data"], "%d/%m/%Y").date()

    def bons(lista):
        for x in lista:
            pct = numero(x.get("volumeUtil"))
            if x.get("estado") != "TOTAL" and pct is not None and 0 <= pct <= 200 and x.get("data") not in (None, "-"):
                yield (chave(x["estado"]), chave(x["reservatorio"]), chave(x["municipio"])), pct, x

    velho = {k: (pct, data(x)) for k, pct, x in bons(antes)}
    out, perdidos = [], []
    for k, pct, x in bons(atual):
        d = data(x)
        if not 0 <= (hoje - d).days <= 30:
            continue
        lugar = lugares.get(k[0] + "|" + k[2])
        if not lugar:
            perdidos.append(x["municipio"])
            continue
        tendencia = None
        if k in velho and (d - velho[k][1]).days >= 5:
            dif = pct - velho[k][0]
            tendencia = "subindo" if dif > 0.3 else "descendo" if dif < -0.3 else "estável"
        out.append(
            {"nome": _titulo(x["reservatorio"]), "uf": k[0], "lat": lugar[0], "lon": lugar[1],
             "volume_pct": round(pct), "tendencia": tendencia, "data": d.isoformat(),
             "capacidade_hm3": numero(x.get("capacidade"))}
        )
    return out, perdidos


def acudes_sem_dado(atual, com_dado, lugares):
    """Açudes que a ANA lista, mas sem medição nos últimos 30 dias."""
    tem = {(a["uf"], chave(a["nome"]), a["lat"]) for a in com_dado}
    out = []
    for x in atual:
        if x.get("estado") in (None, "TOTAL"):
            continue
        uf, lugar = chave(x["estado"]), lugares.get(chave(x["estado"]) + "|" + chave(x["municipio"]))
        if lugar and (uf, chave(x["reservatorio"]), lugar[0]) not in tem:
            out.append({"nome": _titulo(x["reservatorio"]), "uf": uf, "lat": lugar[0], "lon": lugar[1],
                        "volume_pct": None, "tendencia": None, "data": None, "capacidade_hm3": numero(x.get("capacidade"))})
    return out


def acudes(ctx):
    hoje = agora().date()

    def buscar(d):
        # atenção: a ANA lê a data no formato americano (mês/dia/ano)
        r = baixar_json("%s?data=%s&siglaUf=&tipoSistema=1" % (SAR, d.strftime("%m/%d/%Y")), espera=60)
        if not isinstance(r, list):
            raise Falha("a ANA respondeu em formato inesperado")
        return r

    lugares = ler(os.path.join(RAIZ, "base", "lugares_acudes.json"))
    atual = buscar(hoje)
    out, perdidos = ler_acudes(atual, buscar(hoje - dt.timedelta(days=15)), hoje, lugares)
    if len(out) < 100:
        raise Falha("a ANA devolveu só %d açudes com dado recente" % len(out))
    if perdidos:
        print("  açudes sem lugar conhecido:", sorted(set(perdidos)))
    gravar(ctx.estado("acudes.json"), out)
    gravar(ctx.estado("acudes_sem_dado.json"), acudes_sem_dado(atual, out, lugares))
