"""Abre uma Issue quando uma fonte falha 3 vezes seguidas e fecha quando ela volta."""
import json
import os
import subprocess
import sys

from .util import RAIZ, ler

LIMITE = 3
ETIQUETA = "robo-falhou"


def gh(*args):
    return subprocess.run(("gh",) + args, check=True, capture_output=True, text=True).stdout.strip()


def titulo(fonte):
    return "Robô: a fonte '%s' está falhando" % fonte


def main():
    status = ler(os.path.join(sys.argv[1] if len(sys.argv) > 1 else os.path.join(RAIZ, "dados"), "estado", "status.json"))
    abertas = {i["title"]: i["number"] for i in json.loads(
        gh("issue", "list", "--label", ETIQUETA, "--state", "open", "--limit", "50", "--json", "number,title"))}
    for fonte, s in status["fontes"].items():
        numero = abertas.get(titulo(fonte))
        if s["falhas_seguidas"] >= LIMITE and not numero:
            corpo = (
                "A fonte **%s** falhou %d vezes seguidas.\n\n- Erro: `%s`\n- Última vez que funcionou: %s\n\n"
                "O app continua mostrando o último dado bom. Se for só uma queda do site oficial, "
                "esta Issue se fecha sozinha quando ele voltar.\n"
                % (fonte, s["falhas_seguidas"], (s["erro"] or "").replace("`", "'"), s["ultima_atualizacao"] or "nunca")
            )
            gh("label", "create", ETIQUETA, "--color", "B60205", "--force")
            url = gh("issue", "create", "--title", titulo(fonte), "--label", ETIQUETA, "--body", corpo,
                     "--assignee", os.environ["GITHUB_REPOSITORY_OWNER"])
            print("Issue aberta:", url)
            gh("workflow", "run", "conserto.yml", "-f", "issue=" + url.rsplit("/", 1)[1], "-f", "fonte=" + fonte)
        elif numero and s.get("ok"):
            gh("issue", "close", str(numero), "--comment", "A fonte voltou a funcionar. Fechando.")


if __name__ == "__main__":
    main()
