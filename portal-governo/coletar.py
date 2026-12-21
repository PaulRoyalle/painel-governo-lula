#!/usr/bin/env python3
"""Coletor do Portal de Acompanhamento do Governo.

Busca dados oficiais (Banco Central, IBGE, Banco Mundial, Câmara e Senado),
calcula o status das promessas e grava site/dados.json e site/noticias.json.
Só usa a biblioteca padrão do Python. Cada fonte é independente: se uma
falhar, as outras seguem e o site mostra o último valor bom.
"""
import json, os, sys, time, datetime as dt, urllib.request, urllib.parse, urllib.error

RAIZ = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(RAIZ, "site")
CFG = os.path.join(RAIZ, "config")

INICIO_MANDATO = "2027-01-05"   # posse do 4º mandato
INICIO_FEED = "2026-11-01"      # feed do Congresso começa um pouco antes, para já ter conteúdo
CAMARA = "https://dadosabertos.camara.leg.br/api/v2"
SENADO = "https://legis.senado.leg.br/dadosabertos"
TIPOS_FEED = {"PL", "PLP", "PEC", "MPV", "PLN"}

LOG = []
def log(msg):
    LOG.append(msg)
    print(msg, flush=True)

INICIO = time.time()
LIMITE_SEG = 12 * 60   # orçamento total da coleta; depois disso as fontes restantes mantêm o último valor
_estourou = []

def get_json(url, tentativas=3):
    """GET com retentativa. Devolve None se falhar (nunca derruba a coleta)."""
    for i in range(tentativas):
        if time.time() - INICIO > LIMITE_SEG:
            if not _estourou:
                _estourou.append(1)
                log("  tempo da coleta esgotado: fontes restantes ficam com o último valor bom")
            return None
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "portal-acompanhamento-governo/1.0 (+github pages)",
                "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:  # recurso inexistente (ex.: votação simbólica sem orientação): não é falha
                return None
            if i == tentativas - 1:
                log(f"  falhou: {url} -> {e}")
                return None
            time.sleep(2 * (i + 1))
        except Exception as e:
            if i == tentativas - 1:
                log(f"  falhou: {url} -> {e}")
                return None
            time.sleep(2 * (i + 1))

def ler(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return padrao

def gravar(caminho, obj):
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)

def num(v):
    try:
        return float(str(v).replace(",", "."))
    except Exception:
        return None

# ---------------------------------------------------------------- indicadores
SGS = [
    # id, código SGS, nome, unidade, periodicidade, "melhor quando"
    ("selic", 432, "Taxa Selic (meta)", "% a.a.", "diaria", "neutro"),
    ("ipca12", 13522, "Inflação IPCA em 12 meses", "%", "mensal", "baixo"),
    ("desemprego", 24369, "Taxa de desemprego (PNAD Contínua)", "%", "mensal", "baixo"),
    ("divida_bruta", 13762, "Dívida bruta do governo geral", "% do PIB", "mensal", "baixo"),
    ("dolar", 1, "Dólar (PTAX compra)", "R$", "diaria", "neutro"),
    ("endividamento", 29037, "Endividamento das famílias", "% da renda anual", "mensal", "baixo"),
    ("endividamento_sem_casa", 29038, "Endividamento das famílias sem financiamento imobiliário", "% da renda anual", "mensal", "baixo"),
    ("comprometimento", 29034, "Renda comprometida com dívidas", "% da renda", "mensal", "baixo"),
    ("inadimplencia_pf", 21112, "Inadimplência das pessoas físicas (atraso > 90 dias)", "% da carteira", "mensal", "baixo"),
]
GRUPO_SGS = {"endividamento": "familias", "endividamento_sem_casa": "familias",
             "comprometimento": "familias", "inadimplencia_pf": "familias"}

def sgs(codigo, diaria):
    ini = "01/01/2019" if not diaria else "01/01/2023"
    url = (f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"
           f"?formato=json&dataInicial={ini}")
    dados = get_json(url)
    if not isinstance(dados, list) or not dados:
        return None
    pts = []
    for d in dados:
        try:
            dd, mm, aa = d["data"].split("/")
            v = num(d["valor"])
            if v is not None:
                pts.append([f"{aa}-{mm}-{dd}", v])
        except Exception:
            pass
    pts = [p for p in pts if p[0] <= HOJE]  # Selic (432) vem preenchida até a próxima reunião do Copom
    pts.sort()
    if diaria:  # último valor de cada mês, para o gráfico ficar leve
        mens = {}
        for data, v in pts:
            mens[data[:7]] = [data, v]
        ult = pts[-1]
        pts = [mens[k] for k in sorted(mens)]
        pts[-1] = ult
    return pts

def sidra_pib():
    out = {}
    for var in ("6562", "6564"):
        url = (f"https://apisidra.ibge.gov.br/values/t/5932/n1/all/v/{var}"
               f"/p/last%2024/c11255/90707")
        dados = get_json(url)
        if not isinstance(dados, list) or len(dados) < 2:
            continue
        cab = dados[0]
        chave_per = next((k for k, v in cab.items() if str(v).lower().startswith("trimestre (c")), None)
        chave_var = next((k for k, v in cab.items() if str(v).lower().startswith("variável") and k.endswith("N")), None)
        pts, nome = [], None
        for lin in dados[1:]:
            v = num(lin.get("V"))
            per = lin.get(chave_per) if chave_per else None  # ex.: 202603
            if v is None or not per:
                continue
            per = str(per)
            pts.append([f"{per[:4]}-T{int(per[4:])}", v])
            nome = lin.get(chave_var) if chave_var else nome
        if pts:
            out[var] = {"pontos": pts, "nome_api": nome}
    return out

BANCO_MUNDIAL = [
    ("pobreza_extrema", "SI.POV.DDAY", "Pobreza extrema (linha internacional)", "% da população", "baixo"),
    ("gini", "SI.POV.GINI", "Índice de Gini (desigualdade)", "índice", "baixo"),
    ("subalimentacao", "SN.ITK.DEFC.ZS", "Subalimentação (FAO)", "% da população", "baixo"),
    ("pib_per_capita", "NY.GDP.PCAP.KD", "PIB per capita", "US$ constantes", "alto"),
    ("pobreza_aprendizagem", "SE.LPV.PRIM", "Pobreza de aprendizagem (crianças de 10 anos que não leem um texto simples)", "%", "baixo"),
    ("capital_humano", "HD.HCI.OVRL", "Índice de Capital Humano (Banco Mundial)", "0 a 1", "alto"),
    ("alfabetizacao_adultos", "SE.ADT.LITR.ZS", "Alfabetização de adultos", "% (15 anos ou mais)", "alto"),
]
GRUPO_BM = {"pib_per_capita": "economia", "pobreza_aprendizagem": "educacao",
            "capital_humano": "educacao", "alfabetizacao_adultos": "educacao"}

def banco_mundial(codigo):
    url = f"https://api.worldbank.org/v2/country/BRA/indicator/{codigo}?format=json&per_page=60"
    d = get_json(url)
    if not isinstance(d, list) or len(d) < 2 or not d[1]:
        return None
    pts = [[x["date"], round(x["value"], 3)] for x in d[1] if x.get("value") is not None]
    pts.sort()
    return pts[-25:]

def coletar_indicadores(antigo):
    ind = {}
    velhos = antigo.get("indicadores", {})
    def guardar(id_, obj, pts):
        if pts:
            obj["pontos"] = pts
            obj["atualizado"] = HOJE
            ind[id_] = obj
        elif id_ in velhos:  # mantém o último bom
            ind[id_] = dict(velhos[id_], aviso="fonte indisponível na última coleta")
    for id_, cod, nome, un, per, melhor in SGS:
        log(f"SGS {cod} {nome}")
        guardar(id_, {"nome": nome, "unidade": un, "melhor": melhor, "grupo": GRUPO_SGS.get(id_, "economia"),
                      "fonte": f"Banco Central, SGS {cod}",
                      "link": f"https://www3.bcb.gov.br/sgspub/consultarvalores/consultarValoresSeries.do?method=consultarValores&optSelecionaSerie={cod}"},
               sgs(cod, per == "diaria"))
    log("IBGE PIB")
    pib = sidra_pib()
    for var, id_, nome in (("6562", "pib_4tri", "PIB: crescimento em 4 trimestres"),
                           ("6564", "pib_tri", "PIB: trimestre contra o anterior")):
        p = pib.get(var)
        guardar(id_, {"nome": nome, "unidade": "%", "melhor": "alto", "grupo": "economia",
                      "fonte": "IBGE, Contas Nacionais Trimestrais (tabela 5932)",
                      "nome_api": (p or {}).get("nome_api"),
                      "link": "https://sidra.ibge.gov.br/tabela/5932"}, (p or {}).get("pontos"))
    for id_, cod, nome, un, melhor in BANCO_MUNDIAL:
        log(f"Banco Mundial {cod}")
        guardar(id_, {"nome": nome, "unidade": un, "melhor": melhor, "grupo": GRUPO_BM.get(id_, "social"),
                      "fonte": f"Banco Mundial, {cod}",
                      "link": f"https://data.worldbank.org/indicator/{cod}?locations=BR"},
               banco_mundial(cod))
    man = ler(os.path.join(CFG, "manuais.json"), {}).get("series", {})
    for id_, s in man.items():
        ind[id_] = {"nome": s["nome"], "unidade": s["unidade"], "grupo": s.get("grupo", "social"),
                    "melhor": s.get("melhor", "baixo" if id_ == "prodes" else "alto"), "referencia": s.get("referencia"),
                    "fonte": "Registro manual", "link": s.get("fonte"), "nota": s.get("nota"),
                    "pontos": s["pontos"], "manual": True}
    # poder de compra: ganho real do salário mínimo = reajuste / IPCA de dezembro do ano anterior
    sm = dict(man.get("salario_minimo", {}).get("pontos", []))
    ipca = {p[0][:4]: p[1] for p in ind.get("ipca12", {}).get("pontos", []) if p[0][5:7] == "12"}
    ganhos = []
    anos = sorted(sm)
    for a0, a1 in zip(anos, anos[1:]):
        if a0 in ipca:
            ganhos.append([a1, round(((sm[a1] / sm[a0]) / (1 + ipca[a0] / 100) - 1) * 100, 2)])
    if ganhos:
        ind["sm_ganho_real"] = {"nome": "Ganho real do salário mínimo", "unidade": "% acima do IPCA",
                                "melhor": "alto", "grupo": "social", "pontos": ganhos,
                                "fonte": "Cálculo do portal: reajuste do mínimo ÷ IPCA de dezembro do ano anterior",
                                "atualizado": HOJE}
    for v in ind.values():
        p = v.get("pontos") or []
        if len(p) >= 2 and isinstance(p[-1][1], (int, float)) and isinstance(p[-2][1], (int, float)):
            v["variacao"] = round(p[-1][1] - p[-2][1], 3)
    return ind

# ---------------------------------------------------------------- Congresso
def situacao_camara(st):
    d = (st or {}).get("descricaoSituacao") or ""
    t = d.lower()
    if "transformad" in t or "norma jur" in t: return 4, "Virou lei ou emenda"
    if "sanção" in t or "sancao" in t: return 3, "Aguardando sanção"
    if "arquivad" in t: return -1, "Arquivada"
    if "retirad" in t: return -1, "Retirada pelo autor"
    if "rejeitad" in t: return -2, "Rejeitada"
    if "senado" in t: return 2, "Aprovada na Câmara, no Senado"
    if "promulga" in t: return 3, "Aguardando promulgação"
    if "plenário" in t or "plenario" in t or "pauta" in t: return 1, d or "Em tramitação"
    return 1 if d else 0, d or "Apresentada"

def situacao_senado(s):
    if not s: return None
    sit = (s.get("situacaoAtual") or "").upper()
    info = (s.get("ultimaInformacaoAtualizada") or "").upper()
    tram = str(s.get("tramitando", "")).lower().startswith("s")
    if "APROVAD" in sit and ("PUBLICA" in info or "NORMA" in info or "PROMULG" in info or "SANCION" in info):
        return 4, "Aprovada e publicada"
    if "APROVAD" in sit: return 3, "Aprovada no Senado"
    if "REJEIT" in sit: return -2, "Rejeitada no Senado"
    if "ARQUIV" in sit or "PREJUDIC" in sit: return -1, "Arquivada no Senado"
    return (1, "Em tramitação no Senado") if tram else None

def buscar_proposicao(sigla, numero, ano):
    q = get_json(f"{CAMARA}/proposicoes?siglaTipo={sigla}&numero={numero}&ano={ano}")
    if not q or not q.get("dados"):
        return None
    return q["dados"][0]["id"]

def detalhar(pid, cache_vot):
    d = get_json(f"{CAMARA}/proposicoes/{pid}")
    if not d or "dados" not in d:
        return None
    d = d["dados"]
    st = d.get("statusProposicao") or {}
    est, rot = situacao_camara(st)
    p = {"id": pid, "rotulo": f'{d["siglaTipo"]} {d["numero"]}/{d["ano"]}',
         "sigla": d["siglaTipo"], "numero": d["numero"], "ano": d["ano"],
         "ementa": d.get("ementa", ""), "apresentacao": (d.get("dataApresentacao") or "")[:10],
         "situacao_camara": st.get("descricaoSituacao"), "ultima_tramitacao": st.get("descricaoTramitacao"),
         "despacho": (st.get("despacho") or "")[:300], "data_status": (st.get("dataHora") or "")[:10],
         "estagio": est, "situacao": rot,
         "link": f"https://www.camara.leg.br/propostas-legislativas/{pid}"}
    if est in (2, 3) or d["siglaTipo"] in ("PEC", "PLP", "PL", "MPV"):
        sen = get_json(f'{SENADO}/processo?sigla={d["siglaTipo"]}&numero={d["numero"]}&ano={d["ano"]}')
        if isinstance(sen, list) and sen:
            s = sen[0]
            r = situacao_senado(s)
            p["senado"] = {"situacao": s.get("situacaoAtual"), "data": (s.get("dataSituacaoAtual") or "")[:10],
                           "tramitando": s.get("tramitando"), "info": s.get("ultimaInformacaoAtualizada")}
            if r and r[0] > p["estagio"]:
                p["estagio"], p["situacao"] = r
                p["data_status"] = p["senado"]["data"] or p["data_status"]
    v = get_json(f"{CAMARA}/proposicoes/{pid}/votacoes")
    vots = []
    for x in (v or {}).get("dados", [])[:40]:
        vots.append(votacao(x, cache_vot))
    p["votacoes"] = [x for x in vots if x]
    return p

def votacao(x, cache_vot):
    vid = x.get("id")
    if not vid: return None
    if vid in cache_vot:
        return cache_vot[vid]
    o = {"id": vid, "data": x.get("data") or (x.get("dataHoraRegistro") or "")[:10],
         "orgao": x.get("siglaOrgao"), "descricao": (x.get("descricao") or "")[:400],
         "aprovada": x.get("aprovacao"), "proposicao_id": vid.split("-")[0]}
    if o["orgao"] == "PLEN":
        ori = get_json(f"{CAMARA}/votacoes/{vid}/orientacoes") or {}
        gov = next((i.get("orientacaoVoto") for i in ori.get("dados", [])
                    if (i.get("siglaPartidoBloco") or "").lower() == "governo"), None)
        o["orientacao_governo"] = gov
        if gov in ("Sim", "Não") and o["aprovada"] in (0, 1):
            o["governo_venceu"] = (gov == "Sim") == (o["aprovada"] == 1)
    cache_vot[vid] = o
    return o

def feed_executivo():
    itens, pag = [], 1
    while pag <= 10:
        q = get_json(f"{CAMARA}/proposicoes?autor={urllib.parse.quote('Poder Executivo')}"
                     f"&dataApresentacaoInicio={INICIO_FEED}&itens=100&pagina={pag}&ordem=DESC&ordenarPor=id")
        dados = (q or {}).get("dados", [])
        itens += dados
        if len(dados) < 100: break
        pag += 1
    return itens

def plenario(cache_vot):
    """Votações do Plenário da Câmara desde o início do feed, com orientação do governo."""
    hoje = dt.date.today()
    ini = dt.date.fromisoformat(INICIO_FEED)
    out = []
    while ini <= hoje:
        fim = min(dt.date(ini.year + (ini.month // 12), ini.month % 12 + 1, 1) - dt.timedelta(days=1), hoje)
        q = get_json(f"{CAMARA}/votacoes?idOrgao=180&dataInicio={ini}&dataFim={fim}&itens=200&ordem=DESC&ordenarPor=dataHoraRegistro")
        for x in (q or {}).get("dados", []):
            v = votacao(x, cache_vot)
            if v: out.append(v)
        ini = fim + dt.timedelta(days=1)
    return out

def terminal(p):
    return p.get("estagio", 0) >= 4 or p.get("estagio", 0) < 0

def coletar_congresso(promessas, antigo):
    """Atualiza o que já se conhecia; nada some se uma fonte falhar ou o tempo acabar."""
    cache_vot = {v["id"]: v for v in antigo.get("plenario", [])}
    for p in antigo.get("proposicoes", {}).values():
        for v in p.get("votacoes", []):
            cache_vot.setdefault(v["id"], v)
    props = {k: dict(v, promessas=[]) for k, v in antigo.get("proposicoes", {}).items()}
    def atualizar(pid):
        pid = str(pid)
        velho = props.get(pid)
        if velho and terminal(velho):
            return velho
        d = detalhar(pid, cache_vot)
        if d:
            d["promessas"] = []
            if velho and velho.get("do_executivo"):
                d["do_executivo"] = True
            props[pid] = d
        return props.get(pid)
    def achar(sigla, numero, ano):
        return next((p for p in props.values() if p.get("sigla") == sigla and int(p.get("numero", 0)) == int(numero)
                     and int(p.get("ano", 0)) == int(ano)), None)
    for pr in promessas:
        for ref in pr.get("proposicoes", []):
            log(f"Câmara {ref['sigla']} {ref['numero']}/{ref['ano']}")
            p = achar(ref["sigla"], ref["numero"], ref["ano"])
            pid = p["id"] if p else buscar_proposicao(ref["sigla"], ref["numero"], ref["ano"])
            if pid:
                atualizar(pid)
    log("Câmara: feed do Executivo")
    sancoes = {str(f["id"]): f for f in antigo.get("sancoes", [])}
    for x in feed_executivo():
        sig = x.get("siglaTipo")
        ementa = x.get("ementa", "")
        if sig == "MSC" and "sanção" in ementa.lower():
            sancoes[str(x["id"])] = {"id": x["id"], "tipo": "sancao", "rotulo": f'MSC {x["numero"]}/{x["ano"]}',
                         "ementa": ementa, "data": (x.get("dataApresentacao") or "")[:10],
                         "link": f'https://www.camara.leg.br/propostas-legislativas/{x["id"]}'}
        elif sig in TIPOS_FEED:
            p = atualizar(x["id"])
            if p:
                p["do_executivo"] = True
    # projetos do Executivo já conhecidos que não vieram no feed desta vez também são atualizados
    for pid, p in list(props.items()):
        if p.get("do_executivo") and not terminal(p):
            atualizar(pid)
    # vínculos com promessas: refeitos a cada coleta a partir do config
    for pr in promessas:
        for ref in pr.get("proposicoes", []):
            p = achar(ref["sigla"], ref["numero"], ref["ano"])
            if p and pr["id"] not in p["promessas"]:
                p["promessas"].append(pr["id"])
        for pal in pr.get("palavras", []):
            for p in props.values():
                if p.get("do_executivo") and pal.lower() in (p.get("ementa") or "").lower():
                    if pr["id"] not in p["promessas"]:
                        p["promessas"].append(pr["id"])
    log("Câmara: votações do Plenário")
    plenario(cache_vot)
    plen = [v for v in cache_vot.values() if v.get("orgao") == "PLEN" and (v.get("data") or "") >= INICIO_FEED]
    return props, sorted(sancoes.values(), key=lambda f: f["data"], reverse=True)[:300], plen

# ---------------------------------------------------------------- promessas
def avaliar(promessas, ind, props):
    out = []
    for pr in promessas:
        r = {k: pr.get(k) for k in ("id", "tema", "titulo", "descricao", "tipo")}
        ligadas = [p for p in props.values() if pr["id"] in p.get("promessas", [])]
        r["proposicoes"] = [p["id"] for p in ligadas]
        status, motivo = "sem_dado", "Sem dado automático ainda."
        if pr["tipo"] == "legislativa":
            if not ligadas:
                status, motivo = "nao_iniciada", "Nenhum projeto ligado a esta promessa no Congresso ainda."
            else:
                melhor = max(ligadas, key=lambda p: p["estagio"])
                e = melhor["estagio"]
                if e >= 4:
                    status = "andamento" if pr.get("requer_execucao") else "cumprida"
                    motivo = f'{melhor["rotulo"]}: {melhor["situacao"]}.' + (" Falta o governo executar." if pr.get("requer_execucao") else "")
                elif e > 0:
                    status, motivo = "andamento", f'{melhor["rotulo"]}: {melhor["situacao"]}.'
                elif e < 0:
                    status, motivo = "parada", f'{melhor["rotulo"]}: {melhor["situacao"]}.'
                else:
                    status, motivo = "andamento", f'{melhor["rotulo"]} apresentado.'
        elif pr["tipo"] == "indicador":
            i = ind.get(pr.get("indicador"), {})
            pts = [p for p in i.get("pontos", []) if isinstance(p[1], (int, float))]
            r["indicador"] = pr.get("indicador")
            regra = pr.get("regra")
            if len(pts) >= 2:
                ult, ant = pts[-1], pts[-2]
                if regra == "positivo_todo_ano":
                    mand = [p for p in pts if p[0] >= INICIO_MANDATO[:4]]
                    base = mand or pts[-1:]
                    ok = all(p[1] > 0 for p in base)
                    status = "cumprida" if ok else "descumprida"
                    motivo = f"Ganho real em {ult[0]}: {ult[1]:+.2f}%."
                elif regra == "queda_ate_zero":
                    status = "andamento" if ult[1] < ant[1] else "parada"
                    if ult[1] <= 0: status = "cumprida"
                    motivo = f"{ult[0]}: {ult[1]:,.0f} {i.get('unidade','')} ({'queda' if ult[1] < ant[1] else 'alta'} frente a {ant[0]}). Meta: zero até {pr.get('meta_ano')}.".replace(",", ".")
                elif regra == "queda":
                    status = "andamento" if ult[1] <= ant[1] else "parada"
                    motivo = f"{per(ult[0])}: {fmt(ult[1])} {i.get('unidade','')} (antes: {fmt(ant[1])} em {per(ant[0])})."
                else:
                    status = "acompanhamento"
                    motivo = f"{per(ult[0])}: {fmt(ult[1])} {i.get('unidade','')} (antes: {fmt(ant[1])} em {per(ant[0])})."
            elif pts:
                status, motivo = "acompanhamento", f"Só há um dado: {pts[-1][0]}."
        if pr.get("manual"):
            status = pr["manual"]["status"]
            motivo = pr["manual"].get("nota", motivo)
            r["manual"] = True
            r["data_manual"] = pr["manual"].get("data")
        r["status"], r["motivo"] = status, motivo
        out.append(r)
    return out

def placar(avaliadas):
    peso = {"cumprida": 1, "andamento": 0.5, "parada": 0, "nao_iniciada": 0, "descumprida": 0}
    contaveis = [a for a in avaliadas if a["status"] in peso]
    cont = {s: sum(1 for a in avaliadas if a["status"] == s)
            for s in ("cumprida", "andamento", "nao_iniciada", "parada", "descumprida", "acompanhamento", "sem_dado")}
    indice = round(100 * sum(peso[a["status"]] for a in contaveis) / len(contaveis)) if contaveis else None
    return {"indice": indice, "contagem": cont, "avaliadas": len(contaveis), "total": len(avaliadas)}

# ---------------------------------------------------------------- plano de governo e impostos
PESO = {"cumprida": 1, "andamento": 0.5, "parada": 0, "nao_iniciada": 0, "descumprida": 0}

def avaliar_plano(plano, avaliadas, props):
    """Status de cada item do plano: promessa ligada > manual > projeto do Executivo com as palavras > sem dado."""
    por_id = {a["id"]: a for a in avaliadas}
    eixos = []
    for e in plano.get("eixos", []):
        itens = []
        for it in e["itens"]:
            r = {k: it.get(k) for k in ("id", "texto", "pagina", "promessa")}
            st, mot, links = "sem_dado", "Sem acompanhamento automático ainda.", []
            pr = por_id.get(it.get("promessa"))
            if pr:
                st, mot, links = pr["status"], pr["motivo"], pr.get("proposicoes", [])
            elif it.get("palavras"):
                achados = [p for p in props.values() if p.get("do_executivo")
                           and any(w.lower() in (p.get("ementa") or "").lower() for w in it["palavras"])]
                if achados:
                    melhor = max(achados, key=lambda p: p.get("estagio", 0))
                    st = "cumprida" if melhor.get("estagio", 0) >= 4 else "parada" if melhor.get("estagio", 0) < 0 else "andamento"
                    mot = f'{melhor["rotulo"]}: {melhor["situacao"]}.'
                    links = [p["id"] for p in achados]
            if it.get("manual"):
                st, mot = it["manual"]["status"], it["manual"].get("nota", mot)
                r["manual"] = True
            r.update(status=st, motivo=mot, proposicoes=links)
            itens.append(r)
        av = [i for i in itens if i["status"] in PESO]
        cont = {k: sum(1 for i in itens if i["status"] == k) for k in ("cumprida", "andamento", "nao_iniciada", "parada", "descumprida", "acompanhamento", "sem_dado")}
        eixos.append({"id": e["id"], "numero": e["numero"], "nome": e["nome"], "titulo": e["titulo"], "itens": itens,
                      "total": len(itens), "avaliados": len(av), "contagem": cont,
                      "evolucao": round(100 * sum(PESO[i["status"]] for i in av) / len(av)) if av else None})
    tot = [i for e in eixos for i in e["itens"]]
    av = [i for i in tot if i["status"] in PESO]
    return {"fonte": plano.get("fonte"), "pagina_tse": plano.get("pagina_tse"), "paginas": plano.get("paginas"), "eixos": eixos,
            "total": len(tot), "avaliados": len(av),
            "evolucao": round(100 * sum(PESO[i["status"]] for i in av) / len(av)) if av else None}

PALAVRAS_TRIBUTO = ("tribut", "imposto", "alíquota", "contribuição social", "cofins", "csll", "iof", "ipi ",
                    "imposto de renda", "importação", "isenção", "desoneração", "reoneração", "taxa ")

def projetos_tributarios(props):
    return sorted((p["id"] for p in props.values() if p.get("do_executivo")
                   and any(w in (p.get("ementa") or "").lower() for w in PALAVRAS_TRIBUTO)),
                  key=lambda i: props[str(i)].get("apresentacao", ""), reverse=True)

# ---------------------------------------------------------------- nota do governo
def _clamp(x):
    return max(0.0, min(10.0, x))

def calcular_nota(cfg, ind, pl, aprov):
    """Nota de 0 a 10 por pilar, com o porquê de cada item. Regras em config/nota.json."""
    faixas = cfg.get("faixas", {"bom": 7, "regular": 5})
    def rotulo(n):
        return None if n is None else ("bom" if n >= faixas["bom"] else "regular" if n >= faixas["regular"] else "ruim")
    pilares = []
    for p in cfg.get("pilares", []):
        itens = []
        for it in p.get("itens", []):
            r = {"nome": it.get("nome")}
            if it.get("tipo") == "placar":
                if pl.get("indice") is not None:
                    r.update(nota=pl["indice"] / 10, valor=f'{pl["indice"]} de 100',
                             explica=f'{pl["contagem"]["cumprida"]} cumpridas e {pl["contagem"]["andamento"]} em andamento, de {pl["avaliadas"]} avaliadas.')
            elif it.get("tipo") == "aprovacao":
                pts = aprov.get("pontos") or []
                if pts:
                    d, a, des = pts[-1]
                    saldo = a - des
                    r.update(nota=_clamp((saldo - it["x0"]) / (it["x10"] - it["x0"]) * 10), valor=f"{fmt(a)}% aprovam, {fmt(des)}% desaprovam",
                             explica=f'Saldo de {saldo:+.0f} pontos ({aprov.get("instituto")}, {per(d)}). Saldo zero vale 5; +{it["x10"]} vale 10.')
            else:
                i = ind.get(it["indicador"], {})
                pts = [x for x in i.get("pontos", []) if isinstance(x[1], (int, float))]
                if pts:
                    d, v = pts[-1]
                    u = i.get("unidade", "")
                    if it["regra"] == "meta":
                        dist = abs(v - it["meta"])
                        n = 10 - dist / it["tol"] * 3 if dist <= it["tol"] else 7 - (dist - it["tol"]) * 2.5
                        exp = f'Meta de {fmt(it["meta"])}%, com tolerância até {fmt(it["meta"] + it["tol"])}%.'
                    else:
                        n = (v - it["x0"]) / (it["x10"] - it["x0"]) * 10
                        exp = f'Vale 10 com {fmt(it["x10"])} e 0 com {fmt(it["x0"])}.'
                    r.update(nota=_clamp(n), valor=f"{fmt(v)} {u} ({per(d)})", explica=exp)
            if r.get("nota") is not None:
                r["nota"] = round(r["nota"], 1)
                r["situacao"] = rotulo(r["nota"])
            itens.append(r)
        ns = [x["nota"] for x in itens if x.get("nota") is not None]
        n = round(sum(ns) / len(ns), 1) if ns else None
        pilares.append({"id": p["id"], "nome": p["nome"], "pergunta": p.get("pergunta"), "nota": n,
                        "situacao": rotulo(n), "itens": itens})
    ns = [p["nota"] for p in pilares if p["nota"] is not None]
    nota = round(sum(ns) / len(ns), 1) if ns else None
    return {"nota": nota, "situacao": rotulo(nota), "faixas": faixas, "pilares": pilares}

# ---------------------------------------------------------------- notícias (diferenças)
def gerar_noticias(antigo, novo, noticias):
    vistos = {n["chave"] for n in noticias}
    novas = []
    def add(chave, data, tipo, titulo, texto="", link=""):
        if chave in vistos: return
        vistos.add(chave)
        novas.append({"chave": chave, "data": data or HOJE, "tipo": tipo, "titulo": titulo,
                      "texto": texto, "link": link, "detectado": HOJE})
    props_ant = antigo.get("proposicoes", {})
    for pid, p in novo["proposicoes"].items():
        a = props_ant.get(pid)
        if not a and p.get("do_executivo"):
            add(f"nova-{pid}", p["apresentacao"], "projeto", f'Governo apresentou {p["rotulo"]}', p["ementa"], p["link"])
        elif a and a.get("situacao") != p.get("situacao"):
            add(f"sit-{pid}-{p['situacao']}", p["data_status"], "tramitacao",
                f'{p["rotulo"]}: {p["situacao"]}', p["ementa"], p["link"])
        for v in p.get("votacoes", []):
            if v.get("orgao") == "PLEN":
                res = "aprovado" if v.get("aprovada") == 1 else "rejeitado" if v.get("aprovada") == 0 else "votação"
                add(f"vot-{v['id']}", v["data"], "votacao", f'Plenário da Câmara: {p["rotulo"]} — {res}',
                    v["descricao"], p["link"])
    for v in novo["plenario"]:
        if v.get("governo_venceu") is False:
            add(f"der-{v['id']}", v["data"], "derrota", "Governo foi derrotado numa votação do Plenário da Câmara",
                f'Orientação do governo: {v.get("orientacao_governo")}. {v["descricao"]}',
                f'https://www.camara.leg.br/propostas-legislativas/{v["proposicao_id"]}')
    for r in novo["cortes"].get("relatorios", []):
        add(f"corte-{r['ano']}-{r['bimestre']}", r["data"], "corte",
            f"Orçamento {r['ano']}, {r['bimestre']}º bimestre: R$ {fmt(r['bloqueio'] + r['contingenciamento'])} bi contidos",
            f"Bloqueio R$ {fmt(r['bloqueio'])} bi, contingenciamento R$ {fmt(r['contingenciamento'])} bi. {r.get('nota','')}", r.get("fonte", ""))
    for m in novo["fora_plano"]:
        add(f"fora-{m.get('data')}-{m.get('titulo','')[:40]}", m.get("data"), "fora_plano", m.get("titulo", ""), m.get("descricao", ""), m.get("link", ""))
    na, nn = antigo.get("nota", {}), novo.get("nota", {})
    if na.get("situacao") and nn.get("situacao") and na["situacao"] != nn["situacao"]:
        add(f"nota-{HOJE}-{nn['situacao']}", HOJE, "nota", f"Nota do governo mudou de {na['situacao']} para {nn['situacao']}",
            f"Nota atual: {fmt(nn['nota'])} de 10 (antes {fmt(na['nota'])}).")
    ap = (novo.get("aprovacao") or {}).get("pontos") or []
    if ap:
        d, a, des = ap[-1]
        add(f"aprov-{d}", d, "aprovacao", f"Pesquisa {novo['aprovacao'].get('instituto')}: {fmt(a)}% aprovam e {fmt(des)}% desaprovam o governo",
            "", novo["aprovacao"].get("fonte", ""))
    for m in (novo.get("impostos") or {}).get("medidas", []):
        add(f"imp-{m['data']}-{m['titulo'][:40]}", m["data"] if len(m["data"]) > 4 else m["data"] + "-01", "imposto",
            f"Impostos: {m['titulo']} ({m['tipo']})", m.get("o_que", ""), m.get("fonte", ""))
    for pid in (novo.get("impostos") or {}).get("projetos", []):
        p = novo["proposicoes"].get(str(pid))
        if p:
            add(f"impproj-{pid}", p.get("apresentacao"), "imposto", f"Governo enviou proposta sobre tributos: {p['rotulo']}", p.get("ementa", ""), p.get("link", ""))
    for f in novo["sancoes"]:
        add(f"san-{f['id']}", f["data"], "sancao", "Presidente comunicou sanção de lei", f["ementa"], f["link"])
    ind_ant = antigo.get("indicadores", {})
    for k, i in novo["indicadores"].items():
        if i.get("manual") or not i.get("pontos"): continue
        ult = i["pontos"][-1]
        a = ind_ant.get(k, {}).get("pontos")
        if a and a[-1][0] != ult[0] and k not in ("selic", "dolar"):
            add(f"ind-{k}-{ult[0]}", HOJE, "indicador", f'{i["nome"]}: {fmt(ult[1])} {i["unidade"]} ({per(ult[0])})',
                f'Antes: {fmt(a[-1][1])} ({per(a[-1][0])}).', i.get("link", ""))
    for k in ("selic",):
        i, a = novo["indicadores"].get(k), ind_ant.get(k)
        if i and a and i["pontos"] and a.get("pontos") and i["pontos"][-1][1] != a["pontos"][-1][1]:
            add(f"selic-{i['pontos'][-1][0]}", i["pontos"][-1][0], "indicador",
                f'Copom mudou a Selic para {fmt(i["pontos"][-1][1])}% ao ano',
                f'Antes: {fmt(a["pontos"][-1][1])}%.', i.get("link", ""))
    for pa, pn in zip(antigo.get("promessas", []), novo["promessas"]):
        if pa.get("id") == pn["id"] and pa.get("status") != pn["status"]:
            add(f"prom-{pn['id']}-{pn['status']}-{HOJE}", HOJE, "promessa",
                f'Promessa "{pn["titulo"]}" mudou para {ROT_STATUS.get(pn["status"], pn["status"])}', pn["motivo"])
    return sorted(novas + noticias, key=lambda n: (n["data"], n["detectado"]), reverse=True)[:600]

ROT_STATUS = {"cumprida": "cumprida", "andamento": "em andamento", "parada": "parada",
              "descumprida": "descumprida", "nao_iniciada": "não iniciada", "acompanhamento": "em acompanhamento", "sem_dado": "sem dado"}

MESES = "jan fev mar abr mai jun jul ago set out nov dez".split()
def per(s):
    s = str(s)
    if len(s) == 10 and s[4] == "-": return f"{MESES[int(s[5:7]) - 1]}/{s[:4]}"
    return s.replace("-T", " T")

def fmt(v):
    if isinstance(v, (int, float)):
        return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")
    return str(v)

# ---------------------------------------------------------------- principal
HOJE = dt.date.today().isoformat()

def main():
    os.makedirs(SITE, exist_ok=True)
    arq_dados = os.path.join(SITE, "dados.json")
    arq_not = os.path.join(SITE, "noticias.json")
    antigo = ler(arq_dados, {})
    promessas = ler(os.path.join(CFG, "promessas.json"), {}).get("promessas", [])
    ind = coletar_indicadores(antigo)
    try:
        props, sancoes, plen = coletar_congresso(promessas, antigo)
    except Exception as e:  # falha do Congresso não derruba indicadores
        log(f"Congresso falhou: {e}")
        props, sancoes, plen = antigo.get("proposicoes", {}), antigo.get("sancoes", []), antigo.get("plenario", [])
    avaliadas = avaliar(promessas, ind, props)
    pv = [v for v in plen if "governo_venceu" in v]
    mand = [v for v in pv if v["data"] >= INICIO_MANDATO]
    base = mand if mand else pv
    governo = {"votacoes": len(base), "vitorias": sum(1 for v in base if v["governo_venceu"]),
               "periodo": "mandato" if mand else "transicao"}
    novo = {"gerado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "inicio_mandato": INICIO_MANDATO, "inicio_feed": INICIO_FEED,
            "indicadores": ind, "proposicoes": props, "sancoes": sancoes,
            "plenario": sorted(plen, key=lambda v: v["data"], reverse=True)[:400],
            "governo_plenario": governo, "promessas": avaliadas, "placar": placar(avaliadas),
            "fonte_plano": ler(os.path.join(CFG, "promessas.json"), {}).get("fonte_plano"),
            "tributaria": ler(os.path.join(CFG, "tributaria.json"), {}),
            "cortes": ler(os.path.join(CFG, "cortes.json"), {}),
            "fora_plano": ler(os.path.join(CFG, "fora_plano.json"), {}).get("medidas", []),
            "log": LOG[-60:]}
    novo["plano"] = avaliar_plano(ler(os.path.join(CFG, "plano.json"), {}), avaliadas, props)
    novo["impostos"] = ler(os.path.join(CFG, "impostos.json"), {})
    novo["impostos"]["projetos"] = projetos_tributarios(props)
    for a in avaliadas:
        a["eixo"] = next((p.get("eixo") for p in promessas if p["id"] == a["id"]), None)
        a["origem"] = next((p.get("origem") for p in promessas if p["id"] == a["id"]), "plano")
    aprov = ler(os.path.join(CFG, "aprovacao.json"), {})
    novo["aprovacao"] = aprov
    novo["nota"] = calcular_nota(ler(os.path.join(CFG, "nota.json"), {}), ind, novo["placar"], aprov)
    hist = [h for h in antigo.get("historico_nota", []) if h[0] != HOJE]
    if novo["nota"]["nota"] is not None:
        hist.append([HOJE, novo["nota"]["nota"]] + [p["nota"] for p in novo["nota"]["pilares"]])
    novo["historico_nota"] = sorted(hist)[-2000:]
    noticias = gerar_noticias(antigo, novo, ler(arq_not, []))
    gravar(arq_dados, novo)
    gravar(arq_not, noticias)
    falhas = sum(1 for l in LOG if "falhou" in l)
    log(f"OK: {len(ind)} indicadores, {len(props)} proposições, {len(plen)} votações, {len(noticias)} notícias, {falhas} falhas")

if __name__ == "__main__":
    main()
