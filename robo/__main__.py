"""O robô. Uso: python3 -m robo [--forcar] [--so fonte,fonte] [--dados pasta]"""
import argparse
import datetime as dt
import os
import sys
import traceback

from . import fontes
from .montar import montar
from .util import RAIZ, Falha, agora, carregar_cidades, de_iso, gravar, iso, ler, sem_segredos

# De quanto em quanto tempo cada fonte é buscada, em minutos. O robô acorda a cada
# hora; a folga de 10 min compensa os atrasos do agendador do GitHub.
FONTES = {
    "avisos": 0,
    "previsao": 170,
    "estacoes": 170,
    "chuva": 170,
    "queimadas": 170,
    "acudes": 23 * 60,
}


class Contexto:
    def __init__(self, pasta, cidades):
        self.pasta, self.cidades = pasta, cidades
        self.status = ler(self.estado("status.json"), {"fontes": {}})

    def estado(self, nome):
        return os.path.join(self.pasta, "estado", nome)

    def site(self, nome):
        return os.path.join(self.pasta, "site", nome)


def esta_na_hora(s, minutos, t):
    # conta do começo da última busca boa: a previsão das 1.794 cidades demora para terminar
    ultima = s.get("ultima_tentativa") if s.get("ok") else s.get("ultima_atualizacao")
    # se falhou, "ultima_atualizacao" não anda, então ele tenta de novo na hora seguinte
    return not ultima or t - de_iso(ultima) >= dt.timedelta(minutes=minutos)


def rodar(ctx, forcar=False, so=None):
    # se um estado novo entrou em estados.json, tudo precisa ser buscado de novo
    codigos = sorted({c["uf"] for c in ctx.cidades})
    if ctx.status.get("estados") != codigos:
        forcar, so = True, None
    ctx.status["estados"] = codigos
    for nome, minutos in FONTES.items():
        s = ctx.status["fontes"].setdefault(nome, {"ultima_atualizacao": None, "falhas_seguidas": 0})
        if so and nome not in so:
            continue
        if nome == "estacoes" and not os.environ.get("INMET_TOKEN", "").strip():
            s.update(ok=None, falhas_seguidas=0, erro=None, observacao="aguardando token do INMET; usando a estimativa do INPE")
            continue
        t = agora()
        if not forcar and not esta_na_hora(s, minutos, t):
            continue
        print("->", nome, flush=True)
        s["ultima_tentativa"] = iso(t)
        s.pop("observacao", None)
        try:
            getattr(fontes, nome)(ctx)
            s.update(ok=True, ultima_atualizacao=iso(agora()), falhas_seguidas=0, erro=None)
            print("   ok em %d s" % (agora() - t).total_seconds(), flush=True)
        except Exception as e:
            texto = str(e) if isinstance(e, Falha) else "erro no programa: %s: %s" % (type(e).__name__, e)
            s.update(ok=False, falhas_seguidas=s["falhas_seguidas"] + 1, erro=sem_segredos(texto)[:300])
            print("   FALHOU:", s["erro"], flush=True)
            if not isinstance(e, Falha):
                print(sem_segredos(traceback.format_exc()), flush=True)
    gravar(ctx.estado("status.json"), ctx.status)
    montar(ctx)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dados", default=os.path.join(RAIZ, "dados"))
    p.add_argument("--forcar", action="store_true", help="busca tudo, mesmo fora da hora")
    p.add_argument("--so", help="só estas fontes, separadas por vírgula")
    a = p.parse_args()
    so = set(a.so.split(",")) if a.so else None
    if so and not so <= set(FONTES):
        sys.exit("Fontes que existem: " + ", ".join(FONTES))
    rodar(Contexto(a.dados, carregar_cidades()), a.forcar, so)


if __name__ == "__main__":
    main()
