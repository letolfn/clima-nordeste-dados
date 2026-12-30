"""Junta o que está em estado/ e escreve os JSON que o app lê. Não usa internet."""
import calendar
import datetime as dt
import os
import shutil

from .util import RAIZ, agora, chave, de_iso, gravar, iso, km, ler, mm

MARGEM = 0.20  # até 20% de diferença conta como "perto do normal"


def normal_da_cidade(c, normais, mes):
    """Média do mês na estação mais perto que tenha valor para aquele mês."""
    com = [n for n in normais if n["mm"][mes - 1] is not None]
    n = min(com, key=lambda n: km(c["lat"], c["lon"], n["lat"], n["lon"]))
    return n["mm"][mes - 1], n["nome"]


def comparar(chuva_mm, normal_mm):
    """Compara com o normal. Diferença menor que 5 mm não quer dizer nada em mês seco."""
    if chuva_mm is None or normal_mm is None:
        return None
    dif = chuva_mm - normal_mm
    if abs(dif) < 5 or abs(dif) <= MARGEM * normal_mm:
        return "perto do normal"
    return "acima do normal" if dif > 0 else "abaixo do normal"


def chuva_da_cidade(c, dias_por_mes, estacoes, hoje):
    """Usa a estação do INMET se houver uma a até 30 km; senão, a estimativa do INPE."""
    perto = [(km(c["lat"], c["lon"], e["lat"], e["lon"]), e) for e in estacoes.values()]
    perto = [p for p in perto if p[0] <= 30 and p[1]["d24"] is not None and p[1]["mes"] is not None
             and agora() - de_iso(p[1]["ate"]) < dt.timedelta(hours=9)]
    if perto:
        e = min(perto, key=lambda p: p[0])[1]
        return {"d24": e["d24"], "mes": e["mes"], "ate": e["ate"], "dia": de_iso(e["ate"]).day, "fonte": "estacao_inmet"}
    ultimo = None
    for m in sorted(dias_por_mes):
        for d in sorted(dias_por_mes[m]):
            if c["ibge"] in dias_por_mes[m][d]:
                ultimo = (m, d)
    if not ultimo:
        return {"d24": None, "mes": None, "ate": None, "dia": None, "fonte": None}
    m, d = ultimo
    do_mes = dias_por_mes.get(hoje.strftime("%Y-%m"), {})
    valores = [v[c["ibge"]] for v in do_mes.values() if c["ibge"] in v]
    completo = valores and m == hoje.strftime("%Y-%m") and len(valores) == int(d)
    return {
        "d24": mm(dias_por_mes[m][d][c["ibge"]]),
        "mes": mm(sum(valores)) if completo else None,
        "ate": "%s-%sT09:00-03:00" % (m, d),  # o dia de chuva fecha às 9h da manhã
        "dia": int(d) if completo else None,
        "fonte": "estimativa_inpe",
    }


def ultimos_30_dias(ibge, dias_por_mes, fim):
    """Soma dos 30 dias que terminam em `fim`. None se faltar algum dia."""
    total = 0.0
    for n in range(30):
        d = fim - dt.timedelta(days=n)
        v = dias_por_mes.get(d.strftime("%Y-%m"), {}).get("%02d" % d.day, {}).get(ibge)
        if v is None:
            return None
        total += v
    return mm(total)


def chuva_por_mes(c, totais, normais, hoje, do_mes):
    """Os últimos 12 meses, para o gráfico. O mês atual ainda está incompleto."""
    out, d = [], hoje.replace(day=1)
    for n in range(12):
        m = d.strftime("%Y-%m")
        v = do_mes if n == 0 else totais.get(m, {}).get(c["ibge"])
        out.append({"mes": m, "mm": None if v is None else round(v), "normal": round(normal_da_cidade(c, normais, d.month)[0])})
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return out[::-1]


def acudes_do_estado(uf_nome, com_dado, sem_dado, cidades_base):
    nomes = {(la, lo): nome for _, nome, la, lo in cidades_base}
    lista = [a for a in com_dado + sem_dado if a["uf"] == chave(uf_nome)]
    lista.sort(key=lambda a: (a["volume_pct"] is None, -(a.get("capacidade_hm3") or 0)))
    return [{"nome": a["nome"], "municipio": nomes.get((a["lat"], a["lon"])), "volume_pct": a["volume_pct"],
             "tendencia": a["tendencia"], "data": a["data"], "capacidade_hm3": a.get("capacidade_hm3")} for a in lista]


def montar(ctx):
    t = agora()
    hoje = t.date()
    prev = ler(ctx.estado("previsao.json"), {})
    acudes = ler(ctx.estado("acudes.json"), [])
    fogo = ler(ctx.estado("queimadas.json"), {})
    estacoes = ler(ctx.estado("estacoes.json"), {})
    normais = ler(os.path.join(RAIZ, "base", "normais.json"))
    avisos = [a for a in ler(ctx.estado("avisos.json"), []) if de_iso(a["fim"]) >= t]
    recentes = {(hoje - dt.timedelta(days=n)).strftime("%Y-%m") for n in range(35)}
    dias_por_mes = {m: ler(ctx.estado("chuva/%s.json" % m), {}) for m in recentes}
    totais = ler(ctx.estado("chuva_meses.json"), {})
    com_chuva = ["%s-%s" % (m, max(d)) for m, d in dias_por_mes.items() if d]
    ultimo_dia = dt.date.fromisoformat(max(com_chuva)) if com_chuva else None
    por_pasta = {}
    for c in ctx.cidades:
        p = prev.get(c["ibge"]) or {"em": None, "dias": []}
        dias = [d for d in p["dias"] if d["data"] >= hoje.isoformat()]
        de_hoje = dias[0] if dias and dias[0]["data"] == hoje.isoformat() else None
        chuva = chuva_da_cidade(c, dias_por_mes, estacoes, hoje)
        normal, estacao = normal_da_cidade(c, normais, hoje.month)
        ate_hoje = None
        if chuva["dia"]:
            ate_hoje = normal * chuva["dia"] / calendar.monthrange(hoje.year, hoje.month)[1]
        acude = None
        if acudes:
            a = min(acudes, key=lambda a: km(c["lat"], c["lon"], a["lat"], a["lon"]))
            acude = {k: a[k] for k in ("nome", "volume_pct", "tendencia", "data")}
            acude["distancia_km"] = round(km(c["lat"], c["lon"], a["lat"], a["lon"]))
        gravar(
            ctx.site("%s/%s.json" % (c["pasta"], c["ibge"])),
            {
                "cidade": c["nome"],
                "atualizado": p["em"],
                "hoje": de_hoje,
                "proximos_dias": [d for d in dias if d is not de_hoje],
                "chuva_24h_mm": chuva["d24"],
                "chuva_mes_mm": chuva["mes"],
                "chuva_ate": chuva["ate"],
                "chuva_fonte": chuva["fonte"],
                "normal_mes_mm": round(normal),
                "normal_ate_hoje_mm": None if ate_hoje is None else round(ate_hoje),
                "normal_estacao": estacao,
                "comparacao": comparar(chuva["mes"], ate_hoje),
                "chuva_30d_mm": ultimos_30_dias(c["ibge"], dias_por_mes, ultimo_dia) if ultimo_dia else None,
                "chuva_meses": chuva_por_mes(c, totais, normais, hoje, chuva["mes"]),
                "acude_mais_perto": acude,
                "queimadas_perto": fogo.get(c["ibge"]),
                "avisos": [
                    {k: a[k] for k in ("id", "evento", "severidade", "inicio", "fim")}
                    for a in avisos if c["ibge"] in a["cidades"]
                ],
            },
        )
        por_pasta.setdefault(c["pasta"], []).append(
            {"nome": c["nome"], "ibge": c["ibge"], "lat": c["lat"], "lon": c["lon"]}
        )
    for pasta, lista in por_pasta.items():
        gravar(ctx.site(pasta + "/cidades.json"), lista)
    base = ler(os.path.join(RAIZ, "base", "cidades.json"))
    sem_dado, estados = ler(ctx.estado("acudes_sem_dado.json"), []), []
    for uf in sorted({c["uf"] for c in ctx.cidades}):
        e = base[uf]
        estados.append({"uf": uf, "nome": e["nome"], "pasta": e["pasta"]})
        gravar(ctx.site(e["pasta"] + "/acudes.json"), acudes_do_estado(e["nome"], acudes, sem_dado, e["cidades"]))
    gravar(ctx.site("estados.json"), estados)
    gravar(ctx.site("avisos.json"), {"atualizado": ctx.status["fontes"].get("avisos", {}).get("ultima_atualizacao"), "avisos": avisos})
    gravar(ctx.site("status.json"), dict(ctx.status, gerado=iso(t)))
    # páginas fixas e textos já aprovados (os que estão na branch main)
    shutil.copytree(os.path.join(RAIZ, "publico"), ctx.site(""), dirs_exist_ok=True)
    for tipo in ("resumos", "curiosidades"):
        origem = os.path.join(RAIZ, "conteudo", tipo)
        nomes = sorted(f for f in os.listdir(origem) if f.endswith(".json"))
        for f in nomes:
            gravar(ctx.site("%s/%s" % (tipo, f)), ler(os.path.join(origem, f)))
        gravar(ctx.site(tipo + "/todos.json"), [ler(os.path.join(origem, f)) for f in reversed(nomes)][:24])
        gravar(ctx.site(tipo + "/ultimo.json"), ler(os.path.join(origem, nomes[-1])) if nomes else None)
