import sys
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Territorio Inteligente", layout="wide")
st.title("Territorio Inteligente - Analise Socioambiental e Geoprocessamento")
st.caption("Por Leonidas Pompeu | Fontes: IBGE, Banco Central (SICOR/Proagro) e INPE")

try:
    import geopandas as gpd
    RAIZ = Path(__file__).resolve().parent
    if str(RAIZ) not in sys.path:
        sys.path.append(str(RAIZ))

    from src.coleta.ibge import (
        buscar_municipio_por_nome,
        coletar_censo_agro_resumo,
        coletar_educacao_municipio,
        coletar_pam_municipal,
        coletar_pib_municipal,
        coletar_pib_setorial,
    )
    from src.coleta.ambiental import (
        calcular_uso_terra_e_carbono,
        coletar_desmatamento_prodes_wfs,
        coletar_focos_queimadas_municipio,
    )

    ARQ_SICOR = RAIZ / "dados" / "processados" / "sicor_resumo_cloud.csv.gz"

    @st.cache_data(ttl=600)
    def carregar_sicor():
        if ARQ_SICOR.exists():
            return pd.read_csv(ARQ_SICOR, dtype={"codigo_ibge": str})
        return pd.DataFrame(columns=["codigo_ibge", "anomes", "qtd_operacoes", "qtd_proagro_rcp"])

    @st.cache_data(ttl=3600)
    def pesquisar_mun(nome, uf):
        return buscar_municipio_por_nome(nome, uf=uf if uf else None)

    @st.cache_data(ttl=3600)
    def carregar_ibge(cod):
        pib = coletar_pib_municipal(cod)
        if not pib.empty:
            pib = pib.dropna(subset=["pib_corrente"]).sort_values("ano")
        return (
            pib,
            coletar_pib_setorial(cod),
            coletar_pam_municipal(cod, ultimos_anos=3),
            coletar_censo_agro_resumo(cod),
            coletar_educacao_municipio(cod),
        )

    st.sidebar.header("Parametros da Pesquisa")
    nome_busca = st.sidebar.text_input("Nome do municipio", value="Ituporanga")
    uf_busca = st.sidebar.text_input("UF (opcional)", value="SC").strip().upper()
    tipo_recorte = st.sidebar.radio("Tipo de Periodo", ["Ano-Safra", "Ano Civil"], horizontal=True)
    MESES = {1: "Jan", 2: "Fev", 3: "Mar", 4: "Abr", 5: "Mai", 6: "Jun", 7: "Jul", 8: "Ago", 9: "Set", 10: "Out", 11: "Nov", 12: "Dez"}

    if tipo_recorte == "Ano Civil":
        ano_sel = st.sidebar.selectbox("Ano", [2026, 2025, 2024, 2023, 2022, 2021, 2020], index=2)
        m_ini = st.sidebar.selectbox("Mes Inicio", list(MESES.keys()), index=0, format_func=lambda x: f"{x:02d} - {MESES[x]}")
        m_fim = st.sidebar.selectbox("Mes Fim", list(MESES.keys()), index=11, format_func=lambda x: f"{x:02d} - {MESES[x]}")
        if m_fim < m_ini:
            m_fim = m_ini
        pares = [(ano_sel, m) for m in range(m_ini, m_fim + 1)]
        rotulo_periodo = f"Ano {ano_sel} ({m_ini:02d}/{ano_sel} a {m_fim:02d}/{ano_sel})"
        ref_curta = str(ano_sel)
    else:
        safra_sel = st.sidebar.selectbox("Safra", ["2025/2026", "2024/2025", "2023/2024", "2022/2023", "2021/2022"], index=1)
        m_ini = st.sidebar.selectbox("Mes Inicio", list(MESES.keys()), index=6, format_func=lambda x: f"{x:02d} - {MESES[x]}")
        m_fim = st.sidebar.selectbox("Mes Fim", list(MESES.keys()), index=5, format_func=lambda x: f"{x:02d} - {MESES[x]}")
        ano1, ano2 = [int(x) for x in safra_sel.split("/")]
        ordem = [7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6]
        i1, i2 = ordem.index(m_ini), ordem.index(m_fim)
        if i2 < i1:
            i2 = i1
        pares = [(ano1 if m >= 7 else ano2, m) for m in ordem[i1 : i2 + 1]]
        rotulo_periodo = f"Safra {safra_sel} ({pares[0][1]:02d}/{pares[0][0]} a {pares[-1][1]:02d}/{pares[-1][0]})"
        ref_curta = safra_sel

    incluir_prodes = st.sidebar.checkbox("Incluir PRODES (Amazonia Legal)", value=False)

    if not nome_busca.strip():
        st.stop()

    df_muns = pesquisar_mun(nome_busca, uf_busca)
    if df_muns.empty:
        st.warning("Municipio nao encontrado ou API do IBGE temporariamente indisponivel.")
        st.stop()

    opcoes = {f"{r['municipio']} - {r['uf']} (IBGE: {r['codigo_ibge']})": r for _, r in df_muns.iterrows()}
    mun_sel = opcoes[st.sidebar.selectbox("Municipio selecionado:", list(opcoes.keys()))]
    cod_ibge = str(mun_sel["codigo_ibge"])
    ym_ini, ym_fim = pares[0][0] * 100 + pares[0][1], pares[-1][0] * 100 + pares[-1][1]

    with st.spinner("Consolidando dados..."):
        df_pib, df_set, df_pam, df_agro, df_edu = carregar_ibge(cod_ibge)
        df_sicor_all = carregar_sicor()
        df_sicor_mun = df_sicor_all[
            (df_sicor_all["codigo_ibge"] == cod_ibge)
            & (df_sicor_all["anomes"] >= ym_ini)
            & (df_sicor_all["anomes"] <= ym_fim)
        ]
        lista_f = []
        for a_m, m_m in pares:
            try:
                g_f = coletar_focos_queimadas_municipio(cod_ibge, ano=a_m, mes=m_m)
                if not g_f.empty:
                    lista_f.append(g_f)
            except Exception:
                pass
        gdf_focos = pd.concat(lista_f, ignore_index=True) if lista_f else gpd.GeoDataFrame()
        gdf_prodes = coletar_desmatamento_prodes_wfs(cod_ibge) if incluir_prodes else gpd.GeoDataFrame()
        df_carb = calcular_uso_terra_e_carbono(cod_ibge, pasta_dados=RAIZ / "dados")

    st.subheader(f"{mun_sel['municipio']} ({mun_sel['uf']}) - IBGE {cod_ibge} | {rotulo_periodo}")
    qtd_ops = int(df_sicor_mun["qtd_operacoes"].sum()) if not df_sicor_mun.empty else 0
    qtd_rcp = int(df_sicor_mun["qtd_proagro_rcp"].sum()) if not df_sicor_mun.empty else 0

    k1, k2, k3, k4 = st.columns(4)
    ano_pib = df_pib["ano"].iloc[-1] if not df_pib.empty else "N/D"
    k1.metric(f"PIB ({ano_pib})", f"R$ {df_pib['pib_corrente'].iloc[-1]/1_000_000:,.2f} Bi" if not df_pib.empty else "N/D")
    k2.metric("Alfabetizacao (2022)", f"{df_edu['valor'].iloc[0]:.2f}%" if not df_edu.empty else "N/D")
    k3.metric(f"SICOR ({ref_curta})", f"{qtd_ops:,}".replace(",", "."))
    k4.metric("Proagro / Queimadas", f"{qtd_rcp:,} RCP | {len(gdf_focos)} focos")

    aba1, aba2, aba3, aba4 = st.tabs(["Economia & Setores", "Social & Censo Agro", "Credito & Proagro", "Ambiental & Mapas"])
    with aba1:
        c1, c2 = st.columns(2)
        with c1:
            if not df_set.empty:
                mapa_s = {"513": "Agropecuaria", "517": "Industria", "6575": "Servicos / Comercio", "525": "Adm. Publica"}
                df_s = df_set.copy()
                df_s["Setor"] = df_s["cod_var"].astype(str).map(mapa_s).fillna(df_s["setor"])
                df_s["R$ Milhoes"] = df_s["valor_mil_rs"] / 1_000
                st.bar_chart(df_s.set_index("Setor")["R$ Milhoes"])
        with c2:
            if not df_pam.empty:
                ult_p = df_pam["ano"].max()
                df_t = df_pam[(df_pam["ano"] == ult_p) & (df_pam["variavel"].str.contains("Valor")) & (df_pam["produto"] != "Total")].sort_values("valor", ascending=False).head(8).copy()
                df_t["R$ Milhoes"] = df_t["valor"] / 1_000
                st.bar_chart(df_t.set_index("produto")["R$ Milhoes"])
    with aba2:
        st.dataframe(df_edu)
        st.dataframe(df_agro)
    with aba3:
        if df_sicor_mun.empty:
            st.info("Sem registros para o periodo selecionado.")
        else:
            st.bar_chart(df_sicor_mun.set_index("anomes")[["qtd_operacoes", "qtd_proagro_rcp"]])
            st.dataframe(df_sicor_mun)
    with aba4:
        st.dataframe(df_carb)
        if not gdf_focos.empty and "geometry" in gdf_focos.columns:
            g_f = gpd.GeoDataFrame(gdf_focos, crs="EPSG:4326")
            st.map(pd.DataFrame({"lat": g_f.geometry.y, "lon": g_f.geometry.x}))

except Exception as erro:
    st.error(f"Erro ao carregar modulo: {erro}")
