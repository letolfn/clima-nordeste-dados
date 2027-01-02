"""Testes sem internet. Rodar: python3 -m unittest"""
import copy
import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

from robo import __main__ as robo
from robo import fontes, grib, montar, resumos, util

AQUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "amostras")
UTC = dt.timezone.utc


def amostra(nome):
    with open(os.path.join(AQUI, nome), encoding="utf-8") as f:
        return json.load(f)


class Fontes(unittest.TestCase):
    def test_previsao(self):
        dias, icones = fontes.ler_previsao(amostra("previsao.json"), "2205003")
        self.assertEqual([d["data"] for d in dias], ["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02"])
        self.assertEqual((dias[0]["max"], dias[0]["min"], dias[0]["umidade_min"]), (39, 27, 25))
        self.assertIn("noite", dias[0])
        self.assertNotIn("noite", dias[2])
        self.assertIn("34", icones)

    def test_previsao_absurda_e_recusada(self):
        b = amostra("previsao.json")
        b["2205003"]["31/12/2026"]["temp_max"] = 390
        with self.assertRaises(util.Falha):
            fontes.ler_previsao(b, "2205003")
        with self.assertRaises(util.Falha):
            fontes.ler_previsao({}, "2205003")

    def test_avisos_so_das_nossas_cidades(self):
        b = amostra("avisos.json")
        todas = {g for l in b.values() for a in l for g in a["geocodes"].split(",") if g}
        self.assertEqual(fontes.ler_avisos(b, {"0000000"}), [])
        a = fontes.ler_avisos(b, todas)
        self.assertEqual(len(a), len({x["id"] for l in b.values() for x in l}))
        self.assertTrue(a[0]["inicio"].endswith("-03:00"))
        with self.assertRaises(util.Falha):
            fontes.ler_avisos({"erro": 1}, todas)

    def test_acudes(self):
        lugares = util.ler(os.path.join(util.RAIZ, "base", "lugares_acudes.json"))
        out, perdidos = fontes.ler_acudes(amostra("acudes_hoje.json"), amostra("acudes_antes.json"), dt.date(2026, 12, 29), lugares)
        self.assertGreater(len(out), 300)
        self.assertEqual(set(perdidos), {"SANTA CRUZ DE MALTA"})
        boc = [a for a in out if a["nome"] == "Bocaina"][0]
        self.assertEqual((boc["volume_pct"], boc["tendencia"]), (50, "descendo"))
        # dado velho demais não entra
        self.assertEqual(fontes.ler_acudes(amostra("acudes_hoje.json"), [], dt.date(2027, 6, 1), lugares)[0], [])

    def test_queimadas_nao_conta_o_mesmo_fogo_duas_vezes(self):
        c = [{"ibge": "1", "lat": -7.6, "lon": -43.0}]
        def f(lat, lon, t):
            return {"lat": str(lat), "lon": str(lon), "data_hora_gmt": t}
        linhas = [f(-7.60, -43.0, "2026-12-29 10:00:00"), f(-7.601, -43.001, "2026-12-29 11:00:00"),
                  f(-7.80, -43.0, "2026-12-29 10:00:00"), f(-9.0, -43.0, "2026-12-29 10:00:00"),
                  f(-7.70, -43.0, "2026-12-27 10:00:00")]
        self.assertEqual(fontes.contar_queimadas(linhas, c, dt.datetime(2026, 12, 29, 12, tzinfo=UTC)), {"1": 2})

    def test_estacao(self):
        fim = dt.datetime(2026, 12, 10, 12, tzinfo=UTC)
        def leituras(faltam=0):
            out, t = [], dt.datetime(2026, 12, 1, 0, tzinfo=UTC)
            while t <= fim:
                out.append({"DT_MEDICAO": t.strftime("%Y-%m-%d"), "HR_MEDICAO": t.strftime("%H%M"), "CHUVA": "0.5"})
                t += dt.timedelta(hours=1)
            return out[: len(out) - 30] + out[len(out) - 30 + faltam :]
        s = fontes.resumir_estacao(leituras(), fim)
        self.assertEqual((s["d24"], s["mes"]), (12, 112.5))
        self.assertIsNone(fontes.resumir_estacao(leituras(faltam=20), fim)["d24"])  # buraco: não inventa
        self.assertIsNone(fontes.resumir_estacao([], fim))

    def test_grib(self):
        with open(os.path.join(AQUI, "chuva.grib2"), "rb") as f:
            b = f.read()
        g = grib.primeira_mensagem(b)
        self.assertEqual((g.nx, g.ny), (1001, 924))
        self.assertAlmostEqual(max(g.v), 254.5)
        self.assertGreaterEqual(min(g.v), 0)
        with self.assertRaises(ValueError):
            grib.primeira_mensagem(b"<html>fora do ar</html>")


class Montagem(unittest.TestCase):
    def test_comparar(self):
        self.assertEqual(montar.comparar(12, 110), "abaixo do normal")
        self.assertEqual(montar.comparar(150, 110), "acima do normal")
        self.assertEqual(montar.comparar(100, 110), "perto do normal")
        self.assertEqual(montar.comparar(0, 1), "perto do normal")  # mês seco
        self.assertIsNone(montar.comparar(None, 110))

    def test_mes_incompleto_nao_vira_total(self):
        c = {"ibge": "1", "lat": 0, "lon": 0}
        dias = {"2026-12": {"01": {"1": 5.0}, "03": {"1": 2.0}}}
        r = montar.chuva_da_cidade(c, dias, {}, dt.date(2026, 12, 3))
        self.assertEqual((r["d24"], r["mes"]), (2, None))
        dias["2026-12"]["02"] = {"1": 0.0}
        self.assertEqual(montar.chuva_da_cidade(c, dias, {}, dt.date(2026, 12, 3))["mes"], 7)

    def test_virada_do_mes(self):
        r = montar.chuva_da_cidade({"ibge": "1", "lat": 0, "lon": 0}, {"2026-12": {"31": {"1": 4.0}}, "2027-01": {}}, {}, dt.date(2027, 1, 1))
        self.assertEqual((r["d24"], r["mes"]), (4, None))


class ParaOApp(unittest.TestCase):
    def test_30_dias(self):
        dias = {"2026-12": {"%02d" % d: {"1": 1.0} for d in range(1, 30)}, "2026-11": {"30": {"1": 5.0}}}
        self.assertEqual(montar.ultimos_30_dias("1", dias, dt.date(2026, 12, 29)), 34)
        del dias["2026-11"]
        self.assertIsNone(montar.ultimos_30_dias("1", dias, dt.date(2026, 12, 29)))

    def test_grafico_de_12_meses(self):
        c = util.carregar_cidades()[0]
        normais = util.ler(os.path.join(util.RAIZ, "base", "normais.json"))
        g = montar.chuva_por_mes(c, {"2026-11": {c["ibge"]: 80.4}}, normais, dt.date(2027, 1, 5), 7)
        self.assertEqual((g[0]["mes"], g[-1]["mes"], len(g)), ("2026-02", "2027-01", 12))
        self.assertEqual((g[-1]["mm"], g[-3]["mm"], g[-2]["mm"]), (7, 80, None))

    def test_lista_de_acudes_do_piaui(self):
        lugares = util.ler(os.path.join(util.RAIZ, "base", "lugares_acudes.json"))
        hoje = amostra("acudes_hoje.json")
        com, _ = fontes.ler_acudes(hoje, [], dt.date(2026, 12, 29), lugares)
        base = util.ler(os.path.join(util.RAIZ, "base", "cidades.json"))["PI"]
        l = montar.acudes_do_estado(base["nome"], com, fontes.acudes_sem_dado(hoje, com, lugares), base["cidades"])
        self.assertEqual(len(l), 25)
        self.assertEqual([a["nome"] for a in l[:3]], ["Jenipapo", "Petrônio Portela", "Bocaina"])
        self.assertTrue(all(a["municipio"] for a in l))
        self.assertIsNone(l[3]["volume_pct"])


class Robo(unittest.TestCase):
    """A regra mais importante: falha nunca apaga dado bom."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cidades = util.carregar_cidades()[:3]
        self.rede = True

    def baixar_json(self, url, **k):
        if not self.rede:
            raise util.Falha("sem conexão")
        ibge = url.rsplit("/", 1)[1]
        hoje, mod = util.agora().date(), amostra("previsao.json")["2205003"]
        return {ibge: {(hoje + dt.timedelta(days=i)).strftime("%d/%m/%Y"): v for i, v in enumerate(mod.values())}}

    def rodar(self):
        ctx = robo.Contexto(self.tmp.name, self.cidades)
        with mock.patch.object(fontes, "baixar_json", self.baixar_json), mock.patch("builtins.print"):
            robo.rodar(ctx, forcar=True, so={"previsao"})
        return ctx

    def cidade(self, ctx):
        return util.ler(ctx.site("%(pasta)s/%(ibge)s.json" % self.cidades[0]))

    def test_falha_mantem_o_ultimo_dado_bom(self):
        with mock.patch.dict(robo.FONTES, {"previsao": 170}, clear=True):
            antes = self.cidade(self.rodar())
            self.assertEqual(antes["hoje"]["max"], 39)
            self.rede = False
            for n in (1, 2, 3):
                ctx = self.rodar()
                s = util.ler(ctx.site("status.json"))["fontes"]["previsao"]
                self.assertEqual((s["ok"], s["falhas_seguidas"]), (False, n))
                self.assertEqual(self.cidade(ctx), antes)
            self.rede = True
            s = self.rodar().status["fontes"]["previsao"]
            self.assertEqual((s["ok"], s["falhas_seguidas"], s["erro"]), (True, 0, None))

    def test_inmet_fora_do_ar_no_meio_para_logo(self):
        self.cidades = util.carregar_cidades()[:200]
        pedidos = []
        def rede(url, **k):
            pedidos.append(url)
            if len(pedidos) > 50:
                raise util.Falha("sem conexão")
            return self.baixar_json(url)
        ctx = robo.Contexto(self.tmp.name, self.cidades)
        with mock.patch.object(fontes, "baixar_json", rede), mock.patch("builtins.print"), \
             mock.patch.dict(robo.FONTES, {"previsao": 170}, clear=True):
            robo.rodar(ctx, forcar=True)
        self.assertLess(len(pedidos), 70)
        self.assertFalse(ctx.status["fontes"]["previsao"]["ok"])
        self.assertEqual(len(util.ler(ctx.estado("previsao.json"))), 50)  # o que veio foi guardado

    def test_erro_de_programa_tambem_nao_derruba(self):
        with mock.patch.dict(robo.FONTES, {"previsao": 170}, clear=True):
            antes = self.cidade(self.rodar())
            with mock.patch.object(fontes, "previsao", side_effect=KeyError("x")):
                ctx = self.rodar()
            self.assertFalse(ctx.status["fontes"]["previsao"]["ok"])
            self.assertEqual(self.cidade(ctx), antes)

    def test_token_nunca_aparece(self):
        with mock.patch.dict(os.environ, {"INMET_TOKEN": "segredo123"}):
            self.assertNotIn("segredo123", util.sem_segredos("falha em /x/segredo123"))

    def test_hora_de_buscar(self):
        t = util.agora()
        s = {"ultima_atualizacao": util.iso(t - dt.timedelta(minutes=100))}
        self.assertFalse(robo.esta_na_hora(s, 170, t))
        self.assertTrue(robo.esta_na_hora(s, 60, t))
        self.assertTrue(robo.esta_na_hora({}, 170, t))
        # a busca demorou 40 min: conta do começo dela, não do fim
        s = {"ok": True, "ultima_tentativa": util.iso(t - dt.timedelta(minutes=180)), "ultima_atualizacao": util.iso(t - dt.timedelta(minutes=140))}
        self.assertTrue(robo.esta_na_hora(s, 170, t))
        self.assertFalse(robo.esta_na_hora(dict(s, ok=False), 170, t))

    def test_todos_os_estados_do_nordeste_estao_prontos(self):
        base = util.ler(os.path.join(util.RAIZ, "base", "cidades.json"))
        self.assertEqual(sum(len(e["cidades"]) for e in base.values()), 1794)
        self.assertEqual(len(util.carregar_cidades()), 1794)


BOM = "No sertão, a chuva é esperança e a previsão não é garantia. " * 9


class Textos(unittest.TestCase):
    def test_mensal(self):
        with tempfile.TemporaryDirectory() as tmp:
            dias = {"%02d" % d: {c["ibge"]: 2.0 for c in util.carregar_cidades()} for d in range(1, 32)}
            util.gravar(os.path.join(tmp, "estado", "chuva", "2026-12.json"), dias)
            pedido = []
            def ia(partes, minimo, maximo):
                pedido.append(partes[-1]["text"])
                return "Chuva em dezembro", "A chuva não veio. " * 20
            with mock.patch.object(resumos, "nota_conjunta", return_value=("u", b"%PDF")), \
                 mock.patch.object(resumos, "noticia_inmet", return_value=("n", "texto")), \
                 mock.patch.object(resumos, "gemini", ia):
                secao, nome, obj, f = resumos.mensal(tmp, dt.date(2027, 1, 2))
            self.assertEqual((secao, nome), ("resumos", "2027-01"))
            self.assertTrue(obj["texto"].endswith(resumos.AVISO))
            self.assertEqual(f["chuva_media_mm"], 62)
            self.assertIn("dezembro de 2026", pedido[0])
            self.assertEqual(len(f["por_estado"]), 9)
            with mock.patch.object(resumos, "nota_conjunta", return_value=("u", b"%PDF")), mock.patch("builtins.print"), \
                 mock.patch.object(resumos, "noticia_inmet", side_effect=util.Falha("sem conexão")), \
                 mock.patch.object(resumos, "gemini", ia):
                self.assertEqual(len(resumos.mensal(tmp, dt.date(2027, 1, 2))[2]["fontes"]), 1)
            del dias["31"]
            util.gravar(os.path.join(tmp, "estado", "chuva", "2026-12.json"), dias)
            with self.assertRaises(util.Falha):
                resumos.fatos(tmp, dt.date(2026, 12, 31))

    def test_gemini_usa_o_modelo_reserva(self):
        usados = []
        def rede(url, **k):
            usados.append(url)
            if "flash-latest" in url:
                raise util.Falha("sem conexão")
            return {"candidates": [{"content": {"parts": [{"text": json.dumps({"titulo": "t", "texto": BOM})}]}}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k", "GEMINI_MODELO": ""}), \
             mock.patch.object(resumos, "baixar_json", rede), mock.patch("builtins.print"):
            self.assertEqual(resumos.gemini([], 60, 230, pausa=0)[0], "t")
            self.assertEqual(len(usados), 2)
            with mock.patch.object(resumos, "baixar_json", side_effect=util.Falha("HTTP 503")), self.assertRaises(util.Falha):
                resumos.gemini([], 60, 230, pausa=0)

    def test_texto_ruim_e_recusado(self):
        self.assertEqual(resumos.conferir({"titulo": "t", "texto": BOM}, 60, 230)[1], BOM.strip())
        sem = "Os profetas da chuva sao homens do sertao que observam a natureza. " * 8
        for texto in ("curto", "veja https://x.com " + BOM, sem, BOM + " Isso nao vale."):
            with self.assertRaises(util.Falha):
                resumos.conferir({"titulo": "t", "texto": texto}, 60, 230)


if __name__ == "__main__":
    unittest.main()
