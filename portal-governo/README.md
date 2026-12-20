# Painel do governo 2027–2030

Portal que acompanha sozinho as promessas do plano de governo, os projetos e votações no Congresso e os indicadores do país.
Um robô gratuito do GitHub roda a cada 3 horas, busca os dados nas APIs oficiais e republica o site.

## Colocar no ar (uma vez, ~10 minutos)

1. Crie um repositório **público** no GitHub, por exemplo `painel-governo` (Pages grátis exige repositório público).
2. Envie esta pasta inteira para ele (Git Bash, dentro da pasta):
   ```
   git init
   git add .
   git commit -m "Primeira versão"
   git branch -M main
   git remote add origin https://github.com/SEU_USUARIO/painel-governo.git
   git push -u origin main
   ```
3. No repositório: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. **Actions → Atualizar portal → Run workflow**. Em 1–3 minutos o site fica em
   `https://SEU_USUARIO.github.io/painel-governo/`.

Depois disso você não precisa fazer nada: o robô roda às :17 a cada 3 horas.

## O que é automático

| Parte | Fonte | Frequência da fonte |
|---|---|---|
| Selic, IPCA 12 meses, desemprego, dívida bruta, dólar | Banco Central (SGS) | diária / mensal |
| PIB trimestral | IBGE (SIDRA, tabela 5932) | trimestral |
| Pobreza extrema, Gini, subalimentação, PIB per capita | Banco Mundial | anual |
| Projetos ligados às promessas, projetos novos do Executivo, sanções | Câmara (dados abertos) + Senado (dados abertos) | diária |
| Votações do Plenário e orientação do governo | Câmara | a cada sessão |
| Notícias do painel | Geradas comparando uma coleta com a anterior | a cada coleta |

## O que é manual (edite pelo próprio site do GitHub, botão do lápis)

- `config/promessas.json`: lista de promessas. Para ligar uma promessa a um projeto, acrescente em `proposicoes`
  `{"sigla": "PL", "numero": 123, "ano": 2027}`. Para fixar um status, use `"manual": {"status": "cumprida", "nota": "...", "data": "2027-05-01"}`.
- `config/tributaria.json`: comparativo prometido x implementado da reforma tributária.
- `config/cortes.json`: bloqueios e contingenciamentos de cada relatório bimestral (a cada 2 meses) e outros cortes.
- `config/fora_plano.json`: medidas fora do plano que não passam pelo Congresso (decretos, portarias). As que passam entram sozinhas.
- `config/manuais.json`: dados anuais sem API (IDH, Prodes, salário mínimo, Mapa da Fome). Acrescente o ponto novo quando sair.

Projetos novos do Executivo cuja ementa contém as `palavras` de uma promessa são ligados a ela sozinhos.

## Se algo falhar

- Cada fonte é independente. Se uma API sair do ar, o site mantém o último valor bom e mostra um aviso no card.
- O log da última coleta fica em `site/dados.json` (campo `log`) e na aba **Actions**.
- Se alguma API bloquear os servidores do GitHub, use o plano B: `atualizar_local.bat` no Agendador de Tarefas do Windows
  (precisa de Python e Git instalados e o PC ligado).
- GitHub pausa agendamentos de repositórios sem atividade por 60 dias; os commits do robô mantêm o repositório ativo.

## Testar sem internet

```
python testes/teste_offline.py
```
