"""Gera os arquivos fixos de base/ (cidades, normais e lugares dos açudes).

Só precisa rodar de novo se o IBGE ou o INMET mudarem os dados:
    python3 -m ferramentas.gerar_base
"""
import os
import re
import urllib.parse
import zipfile
import io

from robo.util import RAIZ, baixar, baixar_json, chave, gravar, numero

IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/regioes/2/municipios"
SEDES = (
    "https://geoservicos.ibge.gov.br/geoserver/CCAR/wfs?service=WFS&version=2.0.0&request=GetFeature"
    "&outputFormat=application/json&typeNames=CCAR:BC250_2023_Cidade_P&propertyName=nome,geocodigo,geom"
)
NORMAIS = "https://portal.inmet.gov.br/uploads/normais/"

# Como a ANA escreve -> código IBGE. (Santa Cruz de Malta/PE fica de fora: não dá para saber qual é.)
APELIDOS = {
    "BAHIA|ANAGE CARAIBAS": "Anagé", "BAHIA|CAEM CAPIM GROSSO": "Caém",
    "BAHIA|ITAETE BOA VISTA DO TUPIM": "Itaetê", "BAHIA|JUAZEIRO CURACA": "Juazeiro",
    "BAHIA|LIVRAMENTO": "Livramento de Nossa Senhora", "BAHIA|PIRITIBA MIGUEL CALMON": "Piritiba",
    "BAHIA|PONTO NOVO FILADELFIA": "Ponto Novo", "BAHIA|S DO BONFIM": "Senhor do Bonfim",
    "BAHIA|S JOSE DO JACUIPE": "São José do Jacuípe", "CEARA|DEP IRAPUAN PINHEIRO": "Deputado Irapuan Pinheiro",
    "CEARA|ITAPAGE": "Itapajé", "PARAIBA|BARRA DE S MIGUEL": "Barra de São Miguel",
    "PARAIBA|BELEM DO BREJO DA CRUZ": "Belém do Brejo do Cruz", "PARAIBA|BOQUEIRAO R STO ANT": "Boqueirão",
    "PARAIBA|CANTINGUEIRA": "Catingueira", "PARAIBA|JUAZERINHO": "Juazeirinho",
    "PARAIBA|RIACHO CAVALOS": "Riacho dos Cavalos", "PARAIBA|SANTA TEREZINHA": "Santa Teresinha",
    "PARAIBA|SANTANA GARROTES": "Santana dos Garrotes", "PARAIBA|SERIDO": "São Vicente do Seridó",
    "PARAIBA|SAO DOMINGOS CARIRI": "São Domingos do Cariri", "PARAIBA|SAO J DO BREJO DA CRUZ": "São José do Brejo do Cruz",
    "PARAIBA|SAO JOSE CAIANA": "São José de Caiana", "PARAIBA|SAO JOSE L TAPADA": "São José da Lagoa Tapada",
    "PARAIBA|SAO JOAO RIO PEIXE": "São João do Rio do Peixe", "PARAIBA|SAO SEB UMBUZEIRO": "São Sebastião do Umbuzeiro",
    "PARAIBA|SAO SEB LAGOA ROCA": "São Sebastião de Lagoa de Roça", "PERNAMBUCO|BREJO DA M DE DEUS": "Brejo da Madre de Deus",
    "PERNAMBUCO|CABO": "Cabo de Santo Agostinho", "PERNAMBUCO|CAMOCIM DE S FELIX": "Camocim de São Félix",
    "PERNAMBUCO|IGUARACI INAGAZEIRA": "Iguaracy", "PERNAMBUCO|JABOATAO": "Jaboatão dos Guararapes",
    "PERNAMBUCO|QUIPABA": "Quipapá", "PERNAMBUCO|SAO CAETANO": "São Caitano",
    "PERNAMBUCO|STA C DO CAPIBARIBE": "Santa Cruz do Capibaribe", "PERNAMBUCO|STA MARIA DA BOA VISTA": "Santa Maria da Boa Vista",
    "PERNAMBUCO|SURUBIM CUMARU": "Surubim", "PERNAMBUCO|TAGUARITINGA DO NORTE": "Taquaritinga do Norte",
    "PIAUI|BOM FIM": "Bonfim do Piauí", "PIAUI|DIRCEU ARCO VERDE": "Dirceu Arcoverde",
    "PIAUI|S FCO DO PIAUI": "São Francisco do Piauí", "PIAUI|S JOAO DO PIAUI": "São João do Piauí",
    "PIAUI|S RAIMUNDO NONATO": "São Raimundo Nonato", "RIO GRANDE DO NORTE|ACU": "Assú",
    "RIO GRANDE DO NORTE|OLHO DAGUA DO BORGES": "Olho d'Água do Borges", "SERGIPE|N S DA GLORIA": "Nossa Senhora da Glória",
}


def planilha(b):
    z = zipfile.ZipFile(io.BytesIO(b))
    limpar = lambda s: re.sub("<[^>]+>", "", s)
    textos = [limpar(x) for x in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)]
    for linha in re.findall(r"<row[^>]*>(.*?)</row>", z.read("xl/worksheets/sheet1.xml").decode(), re.S):
        out = {}
        for ref, atr, v in re.findall(r'<c r="([A-Z]+)\d+"([^>/]*)>.*?<v>(.*?)</v>', linha, re.S):
            out[ref] = textos[int(v)] if 't="s"' in atr else v
        yield out


def nome_bonito(s):
    s = re.sub(r"(?<= )(Do|Da|De|Dos|Das)(?= )", lambda m: m.group().lower(), s.title())
    return s.replace("Piaui", "Piauí").replace("Sta. R. de Cassia", "Santa Rita de Cássia")


def main():
    sedes = {}
    for f in baixar_json(SEDES, espera=90)["features"]:
        lon, lat = f["geometry"]["coordinates"]
        sedes[f["properties"]["geocodigo"]] = (round(lat, 4), round(lon, 4), f["properties"]["nome"])
    estados, lugares = {}, {}
    for m in baixar_json(IBGE, espera=60):
        uf, ibge = m["microrregiao"]["mesorregiao"]["UF"], str(m["id"])
        e = estados.setdefault(uf["sigla"], {"pasta": chave(uf["nome"]).lower().replace(" ", "-"), "nome": uf["nome"], "cidades": []})
        lat, lon, _ = sedes[ibge]
        e["cidades"].append([ibge, m["nome"], lat, lon])
        lugares[chave(uf["nome"]) + "|" + chave(m["nome"])] = [lat, lon]
    for ana, nome in APELIDOS.items():
        lugares[ana] = lugares[ana.split("|")[0] + "|" + chave(nome)]
    for ibge, (lat, lon, nome) in sedes.items():
        if ibge.startswith("31") and nome == "Janaúba":  # único açude de MG no sistema do Nordeste
            lugares["MINAS GERAIS|JANAUBA"] = [lat, lon]
    gravar(os.path.join(RAIZ, "base", "cidades.json"), estados)
    gravar(os.path.join(RAIZ, "base", "lugares_acudes.json"), lugares)

    coords = {}
    for r in planilha(baixar(NORMAIS + urllib.parse.quote("Normal-Climatologica-ESTAÇÕES.xlsx"))):
        if numero(r.get("E")) is not None and numero(r.get("F")) is not None:
            coords[str(r.get("B")).strip()] = (round(numero(r["E"]), 4), round(numero(r["F"]), 4))
    oficiais = {(u, chave(c[1])): c[1] for u, e in estados.items() for c in e["cidades"]}
    normais = []
    for r in planilha(baixar(NORMAIS + "Normal-Climatologica-PREC.xlsx")):
        cod = str(r.get("A", "")).strip()
        if cod in coords:
            vals = [numero(r.get(c)) for c in "DEFGHIJKLMNO"]
            nome = re.sub(r"\(.*", "", r["B"]).strip()
            normais.append({"nome": oficiais.get((r["C"], chave(nome)), nome_bonito(nome)), "uf": r["C"], "lat": coords[cod][0], "lon": coords[cod][1],
                            "mm": [None if v is None else round(v, 1) for v in vals]})
    gravar(os.path.join(RAIZ, "base", "normais.json"), normais)
    print({u: len(e["cidades"]) for u, e in estados.items()}, len(lugares), "lugares", len(normais), "normais",
          sum(n["uf"] == "PI" for n in normais), "no PI")


if __name__ == "__main__":
    main()
