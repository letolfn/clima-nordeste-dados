"""Mostra o que a fonte está respondendo agora. Uso: python3 -m robo.diagnostico <fonte>"""
import sys

from . import fontes
from .util import Falha, agora, baixar

ENDERECOS = {
    "previsao": [fontes.PREVMET + "/previsao/2205102"],
    "avisos": [fontes.PREVMET + "/avisos/ativos"],
    "estacoes": [fontes.APITEMPO + "/estacoes/T"],
    "chuva": [fontes.MERGE + "/%s/" % agora().strftime("%Y/%m")],
    "queimadas": [fontes.QUEIMADAS + "/"],
    "acudes": [fontes.SAR + "?data=%s&siglaUf=PI&tipoSistema=1" % agora().strftime("%m/%d/%Y"),
               "https://www.ana.gov.br/sarportal/nordeste-modulo-3.html?siglaUf=PI"],
}

if __name__ == "__main__":
    for url in ENDERECOS[sys.argv[1]]:
        print("==", url)
        try:
            b = baixar(url)
            print(len(b), "bytes\n", b[:1500].decode("utf-8", "replace"))
        except Falha as e:
            print("FALHA:", e)
