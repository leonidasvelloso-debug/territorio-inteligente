"""Consulta de RCP do Proagro a partir do banco local do Sicor."""
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st

DB = Path(__file__).resolve().parents[1] / "dados" / "sicor_local" / "sicor_territorio.db"

NOMES = {
    "#REF_BACEN": "Número interno",
    "NU_ORDEM": "Ordem",
    "DT_ENTREGA": "Entrega",
    "DT_COMUNICACAO": "Comunicação",
    "DT_VISITA": "Visita",
    "DT_INICIO_PLANTIO": "Início do plantio",
    "DT_FIM_PLANTIO": "Fim do plantio",
    "DT_INICIO_EVENTO": "Início do evento",
    "DT_FIM_EVENTO": "Fim do evento",
    "DT_INICIO_COLHEITA": "Início da colheita",
    "DT_FIM_COLHEITA": "Fim da colheita",
    "CD_EVENTO": "Código do evento",
    "EVENTO": "Evento",
    "VL_AREA": "Área",
    "VL_PREV_PROD": "Produção prevista",
    "VL_REC_PREV": "Receita prevista",
}


@st.cache_data(ttl=3600, show_spinner="Consultando o Sicor local...")
def consultar(ref: int):
    with closing(sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)) as con:
        pares = con.execute(
            'SELECT "#REF_BACEN", NU_ORDEM FROM SICOR_COMPLEMENTO_OPERACAO_BASICA '
            'WHERE CAST(REF_BACEN_EFETIVO AS INTEGER) = ?', (ref,)).fetchall()
        chaves = {(int(a), int(b)) for a, b in pares}
        internos = sorted({a for a, _ in chaves}) or [ref]

        def buscar(tabela):
            marcas = ",".join("?" * len(internos))
            sql = f'SELECT * FROM "{tabela}" WHERE CAST("#REF_BACEN" AS INTEGER) IN ({marcas})'
            df = pd.read_sql(sql, con, params=internos)
            if chaves:
                ok = [(int(a), int(b)) in chaves for a, b in zip(df["#REF_BACEN"], df["NU_ORDEM"])]
                df = df.loc[pd.Series(ok, index=df.index, dtype=bool)]
            return df.copy()

        rcp = buscar("RCP_BASICO")
        cop = buscar("SICOR_COP_BASICO")
        local = buscar("SICOR_COMPLEMENTO_OPERACAO_BASICA")
        eventos = pd.read_sql("SELECT * FROM EVENTO_PROAGRO", con)
        carga = pd.read_sql(
            "SELECT TABELA, DATA_CARGA, REGISTROS, STATUS FROM CONTROLE_CARGA "
            "WHERE TABELA LIKE '%RCP%' OR TABELA LIKE '%COP%'", con)

    # Nomes dos eventos vêm da tabela oficial carregada no banco
    mapa = {str(c).strip().lstrip("0"): n
            for c, n in zip(eventos["#CODIGO_EVENTO"], eventos["NOME_EVENTO"])}
    for df in (rcp, cop):
        df["EVENTO"] = [mapa.get(str(c).strip().lstrip("0"), "Não identificado")
                        for c in df["CD_EVENTO"]]
    return rcp, cop, local, carga


def mostrar(df):
    visiveis = [c for c in NOMES if c in df.columns]
    st.dataframe(df[visiveis].rename(columns=NOMES), hide_index=True,
                 use_container_width=True)


st.title("Consulta de RCP do Proagro")
st.caption("Fonte: tabelas do Sicor/Banco Central carregadas no banco local.")

if not DB.exists():
    st.error(f"Banco não encontrado em {DB}. Carregue as tabelas do Sicor antes de consultar.")
    st.stop()

with st.form("busca"):
    texto = st.text_input("Referência BACEN", placeholder="Ex.: 20241109083")
    enviado = st.form_submit_button("Consultar RCP", type="primary")

if enviado:
    digitos = "".join(c for c in texto if c.isdigit())
    if not digitos or len(digitos) > 18:
        st.warning("Digite o número da referência BACEN.")
        st.stop()

    rcp, cop, local, carga = consultar(int(digitos))

    if not local.empty:
        st.write(f"Município (código IBGE): {int(float(local.iloc[0]['CD_IBGE_MUNICIPIO']))}")

    st.subheader("Relatório de comprovação de perdas (RCP)")
    if rcp.empty:
        st.info("Nenhum RCP encontrado para esta referência na base carregada. "
                "Confira o número e a data de carga abaixo.")
    else:
        mostrar(rcp)
        st.download_button("Baixar RCP em CSV",
                           rcp.rename(columns=NOMES).to_csv(index=False, sep=";").encode("utf-8-sig"),
                           file_name=f"rcp_{digitos}.csv", mime="text/csv")

    st.subheader("Comunicação de perdas (COP)")
    if cop.empty:
        st.info("Nenhuma comunicação de perdas encontrada.")
    else:
        mostrar(cop)

    with st.expander("Data de carga das tabelas"):
        st.dataframe(carga, hide_index=True, use_container_width=True)