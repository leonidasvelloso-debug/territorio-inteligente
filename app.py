import io
import sys
from pathlib import Path
import matplotlib.pyplot as plt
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
    from src.pericia.laudo_proagro import (
        EVENTOS_PROAGRO,
        calcular_microtopografia_tpi,
        coletar_reanalise_era5_ciclo,
        buscar_dados_rcp_por_ref,
        emitir_laudo_pericial,
        obter_centroide_municipio,
    )
    from src.coleta.ambiental import (
        calcular_uso_terra_e_carbono,
        coletar_desmatamento_prodes_wfs,
        coletar_focos_queimadas_municipio,
        obter_geometria_municipio,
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

    def montar_prancha_memoria(mun_nome, uf_sigla, cod_ibge, rotulo_card, valor_card, df_pib, df_set, df_edu, qtd_ops, qtd_rcp, gdf_focos, gdf_prodes, incluir_prodes):
        fig = plt.figure(figsize=(14, 15), facecolor="#F4F6F5")

        ax_h = fig.add_axes([0, 0.88, 1, 0.12], facecolor="#1E352F")
        ax_h.set_xticks([]); ax_h.set_yticks([])
        for s in ax_h.spines.values(): s.set_visible(False)
        ax_h.text(0.04, 0.62, "Territorio Inteligente", color="white", fontsize=26, fontweight="bold", va="center")
        ax_h.text(0.04, 0.28, "Analise Socioeconomica, Credito Rural e Geoprocessamento Ambiental", color="#A8C5BC", fontsize=12, va="center")
        ax_h.text(0.96, 0.62, "v1.0 - Portfolio Web", color="#D4E6DF", fontsize=11, fontweight="bold", ha="right", va="center")
        ax_h.text(0.96, 0.28, f"{mun_nome} - {uf_sigla} (IBGE: {cod_ibge})", color="white", fontsize=12, ha="right", va="center")

        fig.text(0.04, 0.845, "Indicadores Territoriais Consolidados", fontsize=16, fontweight="bold", color="#1E352F")
        ax_k = fig.add_axes([0.04, 0.56, 0.45, 0.26], facecolor="white")
        ax_k.set_xticks([]); ax_k.set_yticks([])
        for s in ax_k.spines.values(): s.set_edgecolor("#D0D7D4")

        ano_pib = df_pib["ano"].iloc[-1] if not df_pib.empty else "2023"
        ano_set = df_set["ano"].iloc[0] if not df_set.empty else "2021"
        mapa_s = {"513": "Agropecuaria", "517": "Industria", "6575": "Servicos / Comercio", "525": "Adm. Publica"}
        lider = mapa_s.get(str(df_set["cod_var"].iloc[0]), "N/D") if not df_set.empty else "N/D"

        kpis = {
            rotulo_card: valor_card,
            f"PIB Municipal ({ano_pib})": f"R$ {df_pib['pib_corrente'].iloc[-1]/1_000_000:,.2f} Bilhoes" if not df_pib.empty else "N/D",
            f"Atividade Lider ({ano_set})": lider,
            "Alfabetizacao (Censo 2022)": f"{df_edu['valor'].iloc[0]:.2f}%" if not df_edu.empty else "N/D",
            f"SICOR ({valor_card})": f"{qtd_ops:,} operacoes",
            "Proagro / Queimadas": f"{qtd_rcp:,} RCP | {len(gdf_focos):,} focos",
        }
        for idx, (rot, val) in enumerate(kpis.items()):
            col, lin = idx % 2, idx // 2
            x, y = 0.05 + col * 0.49, 0.78 - lin * 0.30
            ax_k.text(x, y, rot, fontsize=9.5, color="#5A6B65", fontweight="bold")
            ax_k.text(x, y - 0.12, str(val), fontsize=11.5, color="#1E352F", fontweight="bold")

        ax_g = fig.add_axes([0.54, 0.56, 0.42, 0.26], facecolor="white")
        if not df_set.empty:
            nomes = [mapa_s.get(str(c), str(s)[:18]) for c, s in zip(df_set["cod_var"], df_set["setor"])]
            vals = (df_set["valor_mil_rs"] / 1_000).tolist()
            ax_g.barh(nomes[::-1], vals[::-1], color="#2D6A4F")
            ax_g.set_title(f"Valor Adicionado por Setor - {ano_set} (R$ Milhoes)", fontsize=10, fontweight="bold", color="#1E352F")
            ax_g.grid(axis="x", linestyle="--", alpha=0.4)

        fig.text(0.04, 0.50, "Mapas Tematicos (GeoPandas + Dados Oficiais)", fontsize=16, fontweight="bold", color="#1E352F")
        gdf_mun = obter_geometria_municipio(cod_ibge)
        minx, miny, maxx, maxy = gdf_mun.total_bounds
        mx, my = (maxx - minx) * 0.15, (maxy - miny) * 0.15

        estilos = [
            ("#2D6A4F", f"Limite ({ano_pib})"),
            ("#1D3557", f"SICOR ({valor_card})"),
            ("#D8E2DC", f"Queimadas ({len(gdf_focos)})"),
            ("#52B788", "PRODES (2020+)" if incluir_prodes else "Cobertura Territorial"),
        ]
        for i, (cor, tit) in enumerate(estilos):
            x0 = 0.04 + i * 0.235
            ax_m = fig.add_axes([x0, 0.15, 0.215, 0.32], facecolor="white")
            ax_m.set_xticks([]); ax_m.set_yticks([])
            for s in ax_m.spines.values(): s.set_edgecolor("#D0D7D4")
            ax_m.set_xlim(minx - mx, maxx + mx)
            ax_m.set_ylim(miny - my, maxy + my)
            gdf_mun.plot(ax=ax_m, color=cor, edgecolor="#1B4332", linewidth=1.4, alpha=0.85, hatch="//" if i == 3 and gdf_prodes.empty else None)
            if i == 1:
                ax_m.text(gdf_mun.centroid.x.iloc[0], gdf_mun.centroid.y.iloc[0], f"{qtd_ops:,} ops" + chr(10) + f"{qtd_rcp:,} RCP", ha="center", va="center", color="white", fontsize=8.5, fontweight="bold")
            elif i == 2 and not gdf_focos.empty and "geometry" in gdf_focos.columns:
                gpd.GeoDataFrame(gdf_focos, crs="EPSG:4326").plot(ax=ax_m, color="#D62828", markersize=25, edgecolor="white", linewidth=0.5, zorder=5)
            elif i == 3 and not gdf_prodes.empty:
                gdf_prodes.plot(ax=ax_m, color="#E76F51", edgecolor="none", zorder=5)
            ax_m.set_xlabel(tit, fontsize=9.5, fontweight="bold", color="#1E352F", labelpad=8)

        ax_f = fig.add_axes([0, 0.04, 1, 0.06], facecolor="#1E352F")
        ax_f.set_xticks([]); ax_f.set_yticks([])
        for s in ax_f.spines.values(): s.set_visible(False)
        ax_f.text(0.04, 0.5, "GitHub: leonidasvelloso-debug / territorio-inteligente", color="white", fontsize=10.5, fontweight="bold", va="center")
        ax_f.text(0.96, 0.5, "Leonidas Pompeu", color="#D4E6DF", fontsize=10.5, ha="right", va="center")

        buf = io.BytesIO()
        from src.prancha_pam import faixa_pam
        faixa_pam(fig, globals().get("df_pam"))
        plt.savefig(buf, format="png", dpi=180)
        plt.close(fig)
        buf.seek(0)
        return buf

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
        rotulo_card = f"Periodo ({m_ini:02d}/{ano_sel}-{m_fim:02d}/{ano_sel})"
        ref_curta = f"Ano {ano_sel}"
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
        rotulo_card = f"Periodo ({pares[0][1]:02d}/{pares[0][0]}-{pares[-1][1]:02d}/{pares[-1][0]})"
        ref_curta = f"Safra {safra_sel}"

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

    aba1, aba2, aba3, aba4, aba5, aba6 = st.tabs([
        "Economia & Setores", "Social & Censo Agro", "Credito & Proagro", "Ambiental & Mapas", "Portfolio (Prancha PNG)", "Pericia Proagro (Ref. BACEN)"
    ])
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
    with aba5:
        st.markdown("**Prancha Executiva de Portfolio (gerada sob demanda para o municipio e periodo selecionados)**")
        img_buf = montar_prancha_memoria(
            mun_sel["municipio"], mun_sel["uf"], cod_ibge, rotulo_card, ref_curta,
            df_pib, df_set, df_edu, qtd_ops, qtd_rcp, gdf_focos, gdf_prodes, incluir_prodes
        )
        prefixo_arq = mun_sel["municipio"].lower().replace(" ", "_")
        st.download_button(
            label=f"Baixar Prancha PNG ({mun_sel['municipio']} - {mun_sel['uf']})",
            data=img_buf,
            file_name=f"portfolio_{prefixo_arq}.png",
            mime="image/png",
        )
        st.image(img_buf, width=720)


    with aba6:
        st.subheader("Pericia Agroclimatica e Sensoriamento Remoto por Referencia BACEN")
        st.caption("Cruza a operacao/gleba do Proagro (RCP) com microtopografia SRTM/TPI, umidade do solo (0-7cm), balanco hidrico, temperatura ajustada e criterios GEE.")

        c_p1, c_p2 = st.columns([3, 1])
        ref_input = c_p1.text_input("Digite a Referencia BACEN do Proagro (ex: 20241109083)", value="20241109083")
        btn_laudo = c_p2.button("Consultar RCP e Gerar Laudo", type="primary")

        dados_rcp = buscar_dados_rcp_por_ref(ref_input, RAIZ) if ref_input.strip() else {}
        if dados_rcp.get("encontrado"):
            st.success(f"Registro RCP localizado automaticamente para Referencia BACEN {dados_rcp.get('ref_bacen')}!")
            st.dataframe(pd.DataFrame([dados_rcp]))

        ev_padrao = dados_rcp.get("evento_nome", "")
        pl_padrao = dados_rcp.get("dt_plantio") or ""
        co_padrao = dados_rcp.get("dt_colheita") or ""
        ei_padrao = dados_rcp.get("dt_ev_ini") or ""
        ef_padrao = dados_rcp.get("dt_ev_fim") or ""

        with st.expander("Datas e Evento extraidos do RCP (ajuste apenas se necessario)", expanded=True):
            d_col0, d_col1, d_col2, d_col3, d_col4 = st.columns([2, 1.5, 1.5, 1.5, 1.5])
            evento_sel = d_col0.text_input("Evento Comunicado (RCP)", value=ev_padrao)
            dt_plantio = d_col1.text_input("Plantio (RCP)", value=pl_padrao)
            dt_colheita = d_col2.text_input("Colheita (RCP)", value=co_padrao)
            dt_ev_ini = d_col3.text_input("Inicio Evento (RCP)", value=ei_padrao)
            dt_ev_fim = d_col4.text_input("Fim Evento (RCP)", value=ef_padrao)
            if btn_laudo and not all([evento_sel, dt_plantio, dt_colheita, dt_ev_ini, dt_ev_fim]):
                st.error("Dados do RCP ausentes. Preencha com o documento original.")
                st.stop()

        if btn_laudo and ref_input.strip():
            with st.spinner("Cruzando datas do RCP com microtopografia SRTM/TPI e reanalise ERA5-Land..."):
                cod_mun_pericia = dados_rcp.get("codigo_ibge") if dados_rcp.get("codigo_ibge") and dados_rcp.get("codigo_ibge") != "0" else cod_ibge

                lat_g, lon_g, nome_mun_g = obter_centroide_municipio(cod_mun_pericia)
                from src.pericia.rcp_sicor import buscar_centro_gleba
                gleba = buscar_centro_gleba(ref_input, RAIZ)
                if gleba:
                    lat_g, lon_g, n_glebas = gleba
                    nome_mun_g += f" (centro de {n_glebas} gleba(s) do Sicor)"
                else:
                    nome_mun_g += " (ATENCAO: centro do municipio, gleba nao localizada)"
                topo = calcular_microtopografia_tpi(lat_g, lon_g)
                df_clima = coletar_reanalise_era5_ciclo(lat_g, lon_g, dt_plantio, dt_colheita, topo["penalizacao_geada_c"])

                if df_clima.empty:
                    st.error("Nao foi possivel obter a serie climatica para o intervalo de datas informado.")
                else:
                    laudo = emitir_laudo_pericial(
                        ref_bacen=ref_input, municipio_nome=nome_mun_g, lat=lat_g, lon=lon_g,
                        evento_informado=evento_sel, data_plantio=dt_plantio, data_colheita=dt_colheita,
                        data_evento_ini=dt_ev_ini, data_evento_fim=dt_ev_fim, topo=topo, df_clima=df_clima
                    )

                    if laudo["confirmado"]:
                        st.success(laudo["status_laudo"])
                    else:
                        st.warning(laudo["status_laudo"])

                    m1, m2, m3, m4 = st.columns(4)
                    m1.metric("Chuva Ciclo", f"{laudo['metricas']['chuva_ciclo_mm']} mm")
                    m2.metric("Balanco Hidrico", f"{laudo['metricas']['balanco_mm']:+} mm")
                    m3.metric("Umidade Solo Min", f"{laudo['metricas']['umidade_solo_min']} m3/m3")
                    m4.metric("Temp Min Ajustada", f"{laudo['metricas']['tmin_ajustada_c']} C")

                    st.markdown("**Evolucao Diaria: Precipitacao (mm) vs Evapotranspiracao ET0 (mm)**")
                    st.line_chart(df_clima.set_index("date")[["precipitation_sum", "et0_fao_evapotranspiration"]])

                    st.markdown("**Umidade Volumetrica do Solo (0-7cm) e Temperatura Minima Ajustada por TPI**")
                    st.line_chart(df_clima.set_index("date")[["Soil_Moisture_m3m3", "T_min_Ajustada"]])

                    st.markdown("---")
                    st.markdown(laudo["texto_laudo"])

                    st.download_button(
                        label=f"Baixar Laudo Pericial Completo (Ref_{ref_input}.md)",
                        data=laudo["texto_laudo"],
                        file_name=f"laudo_pericial_proagro_{ref_input}.md",
                        mime="text/markdown",
                    )

                    with st.expander("Ver Script Google Earth Engine (GEE) pre-configurado para esta Gleba"):
                        st.code(laudo["script_gee"], language="javascript")

except Exception as erro:
    st.error(f"Erro ao carregar modulo: {erro}")
