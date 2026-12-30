# Clima Nordeste: dados

Sistema que junta dados públicos de clima e publica arquivos JSON pequenos para o app **Clima Nordeste**. Começa com os 224 municípios do Piauí e já está pronto para os outros estados do Nordeste.

## Links

| O quê | Endereço |
|---|---|
| Cidades | https://letolfn.github.io/clima-nordeste-dados/piaui/cidades.json |
| Uma cidade (Itaueira) | https://letolfn.github.io/clima-nordeste-dados/piaui/2205102.json |
| Estados disponíveis | https://letolfn.github.io/clima-nordeste-dados/estados.json |
| Açudes do estado | https://letolfn.github.io/clima-nordeste-dados/piaui/acudes.json |
| Avisos | https://letolfn.github.io/clima-nordeste-dados/avisos.json |
| Situação das fontes | https://letolfn.github.io/clima-nordeste-dados/status.json |
| Último resumo mensal | https://letolfn.github.io/clima-nordeste-dados/resumos/ultimo.json |
| Última curiosidade | https://letolfn.github.io/clima-nordeste-dados/curiosidades/ultimo.json |
| Ícones do tempo | https://letolfn.github.io/clima-nordeste-dados/icones/34.png (troque 34 pelo `icone`) |
| Política de privacidade | https://letolfn.github.io/clima-nordeste-dados/privacidade.html |

`resumos/ultimo.json` e `curiosidades/ultimo.json` valem `null` até você aprovar o primeiro texto.

## O que só você pode fazer

Os Secrets ficam em **Settings → Secrets and variables → Actions → New repository secret**:
https://github.com/letolfn/clima-nordeste-dados/settings/secrets/actions

O robô de dados funciona **sem nenhum** deles. Cada um liga uma parte extra.

### 1. Gemini (textos com IA)
1. Abra https://aistudio.google.com/apikey e crie uma chave (é grátis).
2. Crie o Secret `GEMINI_API_KEY` e cole a chave.

Não ative cobrança nesse projeto do Google, para ficar sempre no plano grátis. O robô usa o modelo `gemini-flash-latest` e, se ele não responder, o `gemini-3.5-flash-lite`. Para usar outro primeiro, crie a variável `GEMINI_MODELO` na aba **Variables**.

### 2. Conserto automático (assinatura Claude Pro)
1. Se ainda não tiver o Claude Code no Terminal, instale: `curl -fsSL https://claude.ai/install.sh | bash`
2. No Terminal, rode `claude setup-token` e entre com a sua conta Claude Pro.
3. Copie o código que aparece e crie o Secret `CLAUDE_CODE_OAUTH_TOKEN`.

O conserto gasta do limite da sua assinatura Pro, e só roda quando algo falha 3 vezes seguidas. Não é preciso instalar o aplicativo do Claude no GitHub. Quando o código vencer, repita os passos.

### 3. Token do INMET (opcional, melhora a chuva)
Sem token, a chuva vem da estimativa do INPE. Com token, as cidades a até 30 km de uma estação passam a usar a chuva medida nela.

Mande um e-mail para `cadastro.act@inmet.gov.br`. Esse endereço vem da documentação de um projeto que usa a API; não achei uma página do INMET que o confirme. Sugestão de texto:

> Olá. Estou fazendo um aplicativo de clima para o Nordeste e gostaria de um token para ler os dados horários das estações automáticas pela API apitempo.inmet.gov.br. O aplicativo será publicado na loja e citará o INMET como fonte. Peço também que confirmem se posso usar assim a previsão e os avisos. Obrigado.

Quando o token chegar, crie o Secret `INMET_TOKEN`. O robô começa a usar sozinho.

## Aprovar pelo celular

O robô nunca publica um texto ou um conserto sozinho. Ele abre um Pull Request e você recebe um e-mail do GitHub.

- **Aprovar:** abra o link do e-mail e toque em **Merge pull request**.
- **Recusar:** toque em **Close pull request**. Nada muda no app.

Se o e-mail não chegar, veja https://github.com/settings/notifications e deixe **Email** ligado em *Participating* e *Watching*.

## Quando cada coisa roda

| O quê | Quando |
|---|---|
| Avisos | a cada 1 hora |
| Previsão, chuva, estações, queimadas | a cada 3 horas |
| Açudes | 1 vez por dia |
| Resumo da quadra chuvosa | todo dia 2 |
| Curiosidade: profetas da chuva | 5 de janeiro |
| Curiosidade: Dia de São José | 10 de março, para dar tempo de aprovar antes do dia 19 |

O GitHub às vezes atrasa os horários em alguns minutos.

Para rodar na hora: aba **Actions → Robô de dados → Run workflow**.

## Adicionar um estado

Edite só o arquivo [`estados.json`](estados.json):

```json
["PI", "CE"]
```

As cidades, as normais e os açudes dos 9 estados já estão em `base/`. Os arquivos novos aparecem em `/ceara/`, `/maranhao/`, `/rio-grande-do-norte/` etc. Cada 100 cidades somam cerca de 1 minuto e meio à busca da previsão. Os textos com IA continuam falando só do Piauí.

## O arquivo de uma cidade

| Campo | Significado |
|---|---|
| `atualizado` | quando a previsão desta cidade foi buscada |
| `hoje`, `proximos_dias` | previsão do INMET. `manha`, `tarde` e `noite` só existem nos 2 primeiros dias |
| `chuva_24h_mm` | chuva das 24 horas que terminaram em `chuva_ate` |
| `chuva_mes_mm` | chuva do dia 1º até `chuva_ate` |
| `chuva_fonte` | `estacao_inmet` (medida) ou `estimativa_inpe` (satélite + pluviômetros) |
| `normal_mes_mm` | média do mês inteiro (INMET, 1991-2020) na estação `normal_estacao` |
| `normal_ate_hoje_mm` | a parte do normal que corresponde aos dias já passados |
| `comparacao` | `acima do normal`, `abaixo do normal` ou `perto do normal` |
| `chuva_30d_mm` | chuva dos últimos 30 dias (estimativa do INPE) |
| `chuva_meses` | os últimos 12 meses, com o normal de cada um. O último é o mês atual, ainda incompleto |
| `acude_mais_perto` | açude mais perto com dado dos últimos 30 dias. Passa de 100% quando está sangrando |
| `queimadas_perto` | locais com fogo a até 50 km da sede, nas últimas 48 horas |
| `avisos` | avisos do INMET para a cidade. Os detalhes estão em `avisos.json`, pelo `id` |

**`null` quer dizer "sem dado".** O app deve mostrar "sem dado", nunca zero. Isso acontece, por exemplo, com a chuva do mês na manhã do dia 1º.

## Como os números são feitos

- **Comparação com o normal:** no dia 10, a chuva é comparada com 10 dias de normal, e não com o mês inteiro. Senão, todo começo de mês pareceria seco. Até 20% de diferença (ou menos de 5 mm) conta como "perto do normal".
- **Chuva:** a estimativa do INPE cobre todas as cidades, mas pode errar em pancadas pequenas. O dia de chuva fecha às 9h da manhã.
- **Queimadas:** vários satélites veem o mesmo fogo. Detecções no mesmo quadrado de cerca de 3 km contam uma vez só, por isso o número é menor que o do site do INPE.
- **Açudes:** a ANA não informa a posição exata, então a distância é até a sede do município do açude. No Piauí, só 3 dos 25 açudes tinham dado em dezembro de 2026 (Jenipapo, Petrônio Portela e Bocaina). Por isso, em muitas cidades o mais perto fica longe ou em outro estado. Use `distancia_km` para decidir se vale mostrar.

## Se algo falhar

- O último dado bom fica no lugar. O erro aparece em `status.json` (`ok: false`).
- Depois de 3 falhas seguidas, o robô abre uma Issue e chama o conserto automático. Se era só o site oficial fora do ar, a Issue se fecha sozinha quando ele volta.

## Fontes e uso no app

| Fonte | Dados |
|---|---|
| [INMET](https://portal.inmet.gov.br) | previsão, avisos, estações e normais 1991-2020 |
| [INPE](https://www.gov.br/inpe) | queimadas, chuva MERGE e nota climática conjunta com INMET e FUNCEME |
| [ANA](https://www.ana.gov.br/sar/nordeste-e-semiarido) | volume dos açudes |
| [IBGE](https://www.ibge.gov.br) | municípios e coordenadas das sedes |

São dados de órgãos públicos federais, de acesso aberto. Não encontrei uma licença escrita que autorize (nem que proíba) o uso comercial da previsão e dos avisos do INMET. Antes de publicar o app na loja, peça essa confirmação no mesmo e-mail do token. Cite sempre as fontes no app.

O endereço de previsão do INMET e o dos açudes da ANA são os que os próprios sites deles usam. Eles não têm documentação oficial e podem mudar sem aviso; o conserto automático existe para isso.

## Para quem programa

Python 3.9 ou mais novo, sem bibliotecas externas.

```bash
python3 -m robo --forcar --so avisos,acudes
python3 -m unittest
python3 -m robo.diagnostico previsao
```

A branch `main` tem o código e os textos aprovados. A branch `dados` tem só os dados mais recentes e é reescrita a cada rodada, para o repositório não crescer. Não edite a branch `dados`.
