"""Teste sem internet: simula as APIs com respostas no formato real e roda o coletor duas vezes.
Uso: python testes/teste_offline.py  (grava num diretório temporário, não mexe no site/)"""
import json, os, sys, tempfile, shutil, re
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import coletar

RODADA = {"n": 1}

def mes(pts):
    return [{"data": f"01/{m}", "valor": str(v)} for m, v in pts]

def falso(url, tentativas=3):
    r = RODADA["n"]
    if "sgs.13522" in url:
        p = [("12/2025", 4.26), ("10/2026", 4.63), ("11/2026", 4.82)] + ([("12/2026", 4.9)] if r == 2 else [])
        return mes(p)
    if "sgs.24369" in url: return mes([("09/2026", 5.2), ("10/2026", 5.1)])
    if "sgs.13762" in url: return mes([("09/2026", 82.95), ("10/2026", 83.70)])
    if "sgs.432" in url: return [{"data": "10/12/2026", "valor": "14.25" if r == 1 else "14.00"}, {"data": "11/12/2026", "valor": "14.25" if r == 1 else "14.00"}]
    if "sgs.1/" in url: return None  # simula fonte fora do ar
    if "apisidra" in url:
        return [{"V": "Valor", "D2N": "Variável", "D3C": "Trimestre (Código)", "D3N": "Trimestre"},
                {"V": "0.3", "D2N": "Taxa X", "D3C": "202602", "D3N": "2º trimestre 2026"},
                {"V": "-0.4", "D2N": "Taxa X", "D3C": "202603", "D3N": "3º trimestre 2026"}]
    if "worldbank" in url:
        return [{"page": 1}, [{"date": "2023", "value": 3.5}, {"date": "2022", "value": 4.0}]]
    if "proposicoes?siglaTipo=PEC&numero=18" in url:
        return {"dados": [{"id": 2500080}]}
    if "proposicoes?siglaTipo=" in url: return {"dados": []}
    if re.search(r"/proposicoes/\d+$", url):
        pid = int(url.rsplit("/", 1)[1])
        return {"dados": {"id": pid, "siglaTipo": "PEC" if pid == 2500080 else "PL", "numero": 18 if pid == 2500080 else 9,
                          "ano": 2025 if pid == 2500080 else 2026, "ementa": "Ementa teste sobre aplicativo" if pid != 2500080 else "Segurança pública",
                          "dataApresentacao": "2025-04-24T08:51",
                          "statusProposicao": {"descricaoSituacao": "Aguardando Apreciação pelo Senado Federal", "dataHora": "2026-03-10T00:00"}}}
    if "/votacoes" in url and "proposicoes/" in url:
        return {"dados": [{"id": "2500080-330", "data": "2026-03-04", "siglaOrgao": "PLEN", "descricao": "Aprovada em 2º turno", "aprovacao": 1}]}
    if "/orientacoes" in url:
        return {"dados": [{"siglaPartidoBloco": "Governo", "orientacaoVoto": "Sim"}, {"siglaPartidoBloco": "PL", "orientacaoVoto": "Não"}]}
    if "processo?sigla=PEC&numero=18" in url:
        return [{"situacaoAtual": "APROVADA", "tramitando": "Não", "ultimaInformacaoAtualizada": "PUBLICACAO_OFICIAL", "dataSituacaoAtual": "2026-11-26"}]
    if "processo?" in url: return []
    if "autor=Poder" in url:
        return {"dados": ([{"id": 9001, "siglaTipo": "PL", "numero": 9, "ano": 2026, "ementa": "Regula trabalho por aplicativo", "dataApresentacao": "2026-12-01"},
                           {"id": 9002, "siglaTipo": "MSC", "numero": 940, "ano": 2026, "ementa": "Comunica a sanção do PL 1/2020", "dataApresentacao": "2026-12-02"}]
                          if r == 2 else [])}
    if "votacoes?idOrgao=180" in url:
        return {"dados": [{"id": "7777-1", "data": "2026-12-03", "siglaOrgao": "PLEN", "descricao": "Requerimento", "aprovacao": 0}]}
    print("URL não simulada:", url)
    return None

def main():
    tmp = tempfile.mkdtemp()
    coletar.SITE = tmp
    coletar.get_json = falso
    coletar.main()
    RODADA["n"] = 2
    coletar.LOG.clear()
    coletar.main()
    d = json.load(open(os.path.join(tmp, "dados.json"), encoding="utf-8"))
    n = json.load(open(os.path.join(tmp, "noticias.json"), encoding="utf-8"))
    st = {p["id"]: p["status"] for p in d["promessas"]}
    assert st["ministerio-seguranca"] == "andamento", st
    assert st["fim-6x1"] == "cumprida"
    assert st["aplicativos"] == "andamento", st["aplicativos"]
    assert st["emendas"] == "nao_iniciada"
    assert st["salario-minimo"] == "cumprida", d["indicadores"].get("sm_ganho_real")
    assert st["desmatamento"] == "andamento"
    assert "dolar" not in d["indicadores"]
    assert d["governo_plenario"]["votacoes"] == 1  # votação de março fica fora do feed (antes de nov/2026)
    tipos = {x["tipo"] for x in n}
    assert {"projeto", "sancao", "indicador", "derrota"} <= tipos, tipos
    print("placar", d["placar"])
    print("notícias:", [x["titulo"] for x in n][:8])
    print("TESTE OK")
    shutil.rmtree(tmp)

main()
