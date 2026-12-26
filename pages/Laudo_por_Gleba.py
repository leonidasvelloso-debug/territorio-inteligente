"""Um laudo por operacao, com analise separada de cada gleba."""
import math
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from src.pericia.laudo_proagro import (calcular_microtopografia_tpi,
    coletar_reanalise_era5_ciclo, emitir_laudo_pericial, obter_centroide_municipio)
from src.pericia.rcp_sicor import buscar_no_banco

DB = RAIZ / "dados" / "sicor_local" / "sicor_territorio.db"


def listar_glebas(ref):
    from shapely import wkt
    glebas = {}
    with closing(sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)) as con:
        ops = con.execute(
            'SELECT "#REF_BACEN", NU_ORDEM FROM SICOR_COMPLEMENTO_OPERACAO_BASICA '
            'WHERE CAST(REF_BACEN_EFETIVO AS INTEGER) = ?', (ref,)).fetchall()
        tabelas = sorted((t for (t,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name LIKE 'SICOR_GLEBAS_WKT%'")), reverse=True)
        for numero, ordem in ops:
            for tabela in tabelas:  # a carga mais recente tem prioridade
                for indice, texto in con.execute(
                        f'SELECT NU_INDICE, GT_GEOMETRIA FROM "{tabela}" '
                        'WHERE CAST(REF_BACEN AS INTEGER) = ? AND CAST(NU_ORDEM AS INTEGER) = ?',
                        (int(numero), int(ordem))):
                    chave = (int(ordem), int(float(indice)))
                    if chave in glebas:
                        continue
                    try:
                        forma = wkt.loads(texto).buffer(0)
                    except Exception:
                        forma = None
                    glebas[chave] = forma
    return [glebas[c] for c in sorted(glebas)]


def analisar(ref, rcp, nome_mun, forma):
    lat, lon = round(forma.centroid.y, 5), round(forma.centroid.x, 5)
    area = forma.area * 111320 ** 2 * math.cos(math.radians(lat)) / 10000
    topo = calcular_microtopografia_tpi(lat, lon)
    clima = coletar_reanalise_era5_ciclo(lat, lon, rcp["dt_plantio"], rcp["dt_colheita"],
                                         topo["penalizacao_geada_c"])
    if clima.empty:
        raise ValueError("sem dados climaticos para o periodo")
    janela = clima["date"].between(rcp["dt_ev_ini"], rcp["dt_ev_fim"])
    if not janela.any():
        raise ValueError("sem dados climaticos na janela do evento")
    laudo = emitir_laudo_pericial(
        ref_bacen=ref, municipio_nome=nome_mun, lat=lat, lon=lon,
        evento_informado=rcp["evento_nome"], data_plantio=rcp["dt_plantio"],
        data_colheita=rcp["dt_colheita"], data_evento_ini=rcp["dt_ev_ini"],
        data_evento_fim=rcp["dt_ev_fim"], topo=topo, df_clima=clima)
    texto = next(v for v in laudo.values() if isinstance(v, str) and "PARECER" in v)
    inicio = texto.find("2. PARAMETROS")
    if inicio >= 0:
        inicio = texto.rfind("\n", 0, inicio) + 1
        fim = texto.find("\n---", inicio)
        texto = texto[inicio:fim if fim >= 0 else None]
    resumo = {"Latitude": lat, "Longitude": lon, "Area aprox. (ha)": round(area, 2),
              "TPI (m)": topo["tpi_m"], "Parecer": laudo["status_laudo"]}
    if hasattr(forma, 'geom_type'):
        from src.pericia.gee_analise import secao_gee
        texto = texto.strip() + '\n\n' + secao_gee(forma, rcp)
    return resumo, texto.strip()


def gerar(ref):
    rcp = buscar_no_banco(ref, RAIZ)
    if not rcp or not rcp.get("encontrado"):
        return {"erro": (rcp or {}).get("aviso", "RCP nao encontrado no banco.")}
    faltando = [c for c in ("evento_nome", "dt_plantio", "dt_colheita", "dt_ev_ini", "dt_ev_fim")
                if not rcp.get(c)]
    if faltando:
        return {"erro": "Dados ausentes no RCP: " + ", ".join(faltando)}
    glebas = listar_glebas(ref)
    if not glebas:
        return {"erro": "Nenhuma gleba encontrada para esta operacao."}
    nome_mun = obter_centroide_municipio(rcp["codigo_ibge"])[2]

    resumos, secoes = [], []
    barra = st.progress(0.0, text="Analisando glebas...")
    for i, forma in enumerate(glebas, 1):
        try:
            if forma is None or forma.is_empty:
                raise ValueError("geometria invalida")
            resumo, texto = analisar(str(ref), rcp, nome_mun, forma)
        except Exception as erro:
            resumo, texto = {"Parecer": f"NAO ANALISADA: {erro}"}, f"NAO ANALISADA: {erro}"
        resumos.append({"Gleba": i, **resumo})
        coord = f"Centro: {resumo.get('Latitude', '-')}, {resumo.get('Longitude', '-')}"
        secoes.append(f"## Gleba {i} de {len(glebas)}\n\n{coord} | Area aprox.: "
                      f"{resumo.get('Area aprox. (ha)', '-')} ha\n\n{texto}")
        barra.progress(i / len(glebas), text=f"Gleba {i} de {len(glebas)}")
    barra.empty()

    quadro = "\n".join(f"| {r['Gleba']} | {r.get('Area aprox. (ha)', '-')} | {r['Parecer']} |"
                       for r in resumos)
    laudo = "\n\n".join([
        f"# Laudo pericial por gleba - Referencia BACEN {ref}",
        f"Municipio: {nome_mun}\n\nEvento informado no RCP: {rcp['evento_nome']}\n\n"
        f"Ciclo: {rcp['dt_plantio']} a {rcp['dt_colheita']}\n\n"
        f"Janela do evento: {rcp['dt_ev_ini']} a {rcp['dt_ev_fim']}",
        f"## Resumo\n\n| Gleba | Area aprox. (ha) | Parecer |\n|---|---|---|\n{quadro}",
        *secoes,
        "## Limitacoes\n\nCada gleba foi analisada pelo ponto central da sua geometria. "
        "Os dados climaticos vem de modelo em grade, com resolucao de varios quilometros; "
        "glebas proximas podem receber valores iguais ou quase iguais, o que nao comprova "
        "condicoes identicas no campo. O parecer requer revisao do responsavel tecnico."])
    return {"laudo": laudo, "resumos": resumos, "ref": ref}


st.title("Laudo por gleba")
with st.form("gleba"):
    texto_ref = st.text_input("Referencia BACEN", placeholder="Ex.: 20261470587")
    enviado = st.form_submit_button("Gerar laudo", type="primary")

if enviado:
    st.session_state.pop("laudo_gleba", None)
    digitos = "".join(c for c in texto_ref if c.isdigit())
    if not digitos or len(digitos) > 18:
        st.warning("Digite o numero da referencia BACEN.")
    elif not DB.exists():
        st.error("Banco local do Sicor nao encontrado.")
    else:
        st.session_state["laudo_gleba"] = gerar(int(digitos))

saida = st.session_state.get("laudo_gleba")
if saida:
    if "erro" in saida:
        st.error(saida["erro"])
    else:
        st.dataframe(pd.DataFrame(saida["resumos"]), hide_index=True)
        st.download_button("Baixar laudo", saida["laudo"].encode("utf-8-sig"),
                           file_name=f"laudo_glebas_{saida['ref']}.md")
        st.markdown(saida["laudo"])