# Clima Nordeste: dados

Robô em Python puro (sem bibliotecas externas, compatível com 3.9) que publica JSON no GitHub Pages para um app usado com internet fraca. O dono não programa: explique tudo em português simples.

- `robo/fontes.py`: uma função por fonte. Baixa, confere e grava em `dados/estado/`.
- `robo/montar.py`: lê `estado/` e escreve `dados/site/`. Não usa internet.
- `robo/__main__.py`: decide o que está na hora e cuida do `status.json`.
- `robo/resumos.py`: textos com Gemini, sempre por Pull Request.
- `base/`: arquivos fixos gerados por `ferramentas/gerar_base.py`.

## Regras
- Falha nunca apaga dado bom: levante `Falha` antes de gravar.
- Sem dado é `null`, nunca zero e nunca um valor inventado.
- Os nomes dos campos do JSON são um contrato com o app. Não renomeie nem remova; só acrescente.
- Tokens só em variáveis de ambiente, nunca em log ou no código.
- Não use Open-Meteo (o plano grátis proíbe uso comercial).
- INMET: no máximo 3 pedidos ao mesmo tempo. Ele recusa o User-Agent padrão das bibliotecas; mantenha o nome próprio e honesto de `util.AGENTE`, sem fingir ser navegador.
- ANA: a API lê a data como mês/dia/ano, mas devolve dia/mês/ano.

## Conferir
`python3 -m unittest` (sem internet) e `python3 -m robo.diagnostico <fonte>` (o que a fonte responde agora).
