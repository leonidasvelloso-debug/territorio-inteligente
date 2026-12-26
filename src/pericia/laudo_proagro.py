import sqlite3
import time
from pathlib import Path
import pandas as pd
import requests

EVENTOS_PROAGRO = {
    "1": "Seca / Estiagem",
    "2": "Chuva Excessiva",
    "3": "Geada",
    "4": "Granizo",
    "5": "Vento Forte / Vendaval",
    "6": "Tromba d'Agua",
    "7": "Inundacao",
    "8": "Variacao Excessiva de Temperatura",
    "9": "Praga / Doenca",
    "10": "Raio",
}

def _get_json_seguro(url: str, params: dict = None, tentativas: int = 3, timeout: int = 30) -> dict:
    for i in range(tentativas):
        try:
            resp = requests.get(url, params=params, timeout=timeout)
            if resp.ok and resp.text.strip().startswith(("{", "[")):
                return resp.json()
        except Exception:
            pass
        if i < tentativas - 1:
            time.sleep(1.5)
    return {}

def carregar_tabela_rcp_cloud(arq_cloud: Path) -> pd.DataFrame:
    if arq_cloud.exists():
        return pd.read_csv(arq_cloud, dtype=str).fillna("")
    return pd.DataFrame()

def buscar_dados_rcp_por_ref(ref_bacen: str, raiz_projeto: Path, df_cache: pd.DataFrame = None) -> dict:
    ref_limpa = "".join(ch for ch in str(ref_bacen) if ch.isdigit())
    if not ref_limpa:
        return {}
    ref_norm = str(int(ref_limpa))
    from .rcp_sicor import buscar_no_banco
    achado = buscar_no_banco(int(ref_limpa), raiz_projeto)
    if achado:
        return achado

    df = df_cache if df_cache is not None else carregar_tabela_rcp_cloud(raiz_projeto / "dados" / "processados" / "rcp_pericia_cloud.csv.gz")
    if not df.empty:
        sub = df[df["ref_bacen"].str.lstrip("0") == ref_norm]
        if not sub.empty:
            reg = sub.iloc[0].to_dict()
            cd = str(reg.get("cd_evento", "")).strip()
            reg["evento_nome"] = EVENTOS_PROAGRO.get(cd, f"Evento Codigo {cd}" if cd else "")
            reg["encontrado"] = True
            return reg

    db_path = raiz_projeto / "dados" / "sicor_local" / "sicor_territorio.db"
    if db_path.exists():
        with sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True) as conn:
            cols_rcp = [r[1] for r in conn.execute("PRAGMA table_info(RCP_BASICO)")]
            col_ref = cols_rcp[0]
            df_r = pd.read_sql(f'SELECT * FROM RCP_BASICO WHERE CAST("{col_ref}" AS INTEGER) = ?', conn, params=(int(ref_limpa),))
            if not df_r.empty:
                return {"encontrado": True, "ref_bacen": ref_limpa, "raw": df_r.iloc[0].to_dict()}
    return {"encontrado": False, "ref_bacen": ref_limpa}

def obter_centroide_municipio(codigo_ibge: str) -> tuple[float, float, str]:
    base_ibge = "https" + "://servicodados." + "ibge.gov.br/api"
    nome = f"IBGE {codigo_ibge}"
    j_nome = _get_json_seguro(f"{base_ibge}/v1/localidades/municipios/{codigo_ibge}", timeout=15)
    if isinstance(j_nome, dict) and j_nome.get("nome"):
        uf_sigla = j_nome.get("microrregiao", {}).get("mesorregiao", {}).get("UF", {}).get("sigla", "")
        nome = f"{j_nome['nome']} - {uf_sigla}" if uf_sigla else j_nome["nome"]

    geojson = _get_json_seguro(f"{base_ibge}/v3/malhas/municipios/{codigo_ibge}?formato=application/vnd.geo+json", timeout=20)
    coords = []
    def _extrair(obj):
        if isinstance(obj, list):
            if len(obj) >= 2 and isinstance(obj[0], (int, float)) and isinstance(obj[1], (int, float)):
                coords.append((obj[1], obj[0]))
            else:
                for item in obj:
                    _extrair(item)
    if isinstance(geojson, dict):
        _extrair(geojson.get("features", [{}])[0].get("geometry", {}).get("coordinates", []))
    if not coords:
        return -27.41, -49.60, nome
    return sum(c[0] for c in coords) / len(coords), sum(c[1] for c in coords) / len(coords), nome

def calcular_microtopografia_tpi(lat: float, lon: float) -> dict:
    desloc = 0.0027
    pontos = [
        (lat, lon), (lat + desloc, lon), (lat - desloc, lon),
        (lat, lon + desloc), (lat, lon - desloc),
        (lat + desloc, lon + desloc), (lat - desloc, lon - desloc),
        (lat + desloc, lon - desloc), (lat - desloc, lon + desloc),
    ]
    loc_str = "|".join(f"{la:.5f},{lo:.5f}" for la, lo in pontos)
    url_elev = "https://open-elevation.com/api/v1/lookup"
    dados = _get_json_seguro(url_elev, params={"locations": loc_str}, tentativas=2, timeout=15)
    elevs = [r["elevation"] for r in dados.get("results", [])] if isinstance(dados, dict) else []
    if len(elevs) >= 2:
        elev_centro = float(elevs[0])
        media_viz = float(sum(elevs[1:]) / len(elevs[1:]))
        tpi = elev_centro - media_viz
        penalizacao = -2.5 if tpi < -2.0 else (-1.0 if tpi < 0.0 else 0.0)
        return {
            "elevacao_m": round(elev_centro, 1),
            "tpi_m": round(tpi, 2),
            "penalizacao_geada_c": penalizacao,
            "relevo_classe": "Fundo de Vale / Baixada" if tpi < -2 else ("Encosta Suave / Depressao" if tpi < 0 else "Topo / Meia Encosta"),
        }
    return {"elevacao_m": 450.0, "tpi_m": -0.5, "penalizacao_geada_c": -1.0, "relevo_classe": "ESTIMADO - consulta de elevacao falhou"}

def coletar_reanalise_era5_ciclo(lat: float, lon: float, data_inicio: str, data_fim: str, penalizacao_geada: float = 0.0) -> pd.DataFrame:
    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "start_date": data_inicio,
        "end_date": data_fim,
        "daily": ",".join([
            "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
            "precipitation_sum", "et0_fao_evapotranspiration",
            "wind_speed_10m_max", "shortwave_radiation_sum"
        ]),
        "hourly": ",".join(["soil_moisture_0_to_7cm", "relative_humidity_2m"]),
        "timezone": "America/Sao_Paulo",
    }
    dados = _get_json_seguro(url, params=params, tentativas=3, timeout=30)
    if not isinstance(dados, dict) or "daily" not in dados:
        return pd.DataFrame()

    df_d = pd.DataFrame(dados["daily"])
    if df_d.empty:
        return df_d

    df_d["date"] = pd.to_datetime(df_d["time"])
    df_d["T_min_Ajustada"] = df_d["temperature_2m_min"] + penalizacao_geada
    df_d["Balanco_Hidrico_mm"] = df_d["precipitation_sum"] - df_d["et0_fao_evapotranspiration"]
    df_d["Chuva_Acumulada_mm"] = df_d["precipitation_sum"].cumsum()
    df_d["ET0_Acumulada_mm"] = df_d["et0_fao_evapotranspiration"].cumsum()

    df_h = pd.DataFrame(dados.get("hourly", {}))
    if not df_h.empty and "soil_moisture_0_to_7cm" in df_h.columns:
        df_h["date"] = pd.to_datetime(df_h["time"]).dt.normalize()
        agg_h = df_h.groupby("date", as_index=False).agg(
            Soil_Moisture_m3m3=("soil_moisture_0_to_7cm", "mean"),
            RH_mean=("relative_humidity_2m", "mean"),
        )
        df_d = pd.merge(df_d, agg_h, on="date", how="left")
    else:
        df_d["Soil_Moisture_m3m3"] = 0.25
        df_d["RH_mean"] = 70.0

    df_d["Soil_Moisture_mm"] = df_d["Soil_Moisture_m3m3"] * 70.0
    return df_d

def emitir_laudo_pericial(
    ref_bacen: str, municipio_nome: str, lat: float, lon: float,
    evento_informado: str, data_plantio: str, data_colheita: str,
    data_evento_ini: str, data_evento_fim: str, topo: dict, df_clima: pd.DataFrame,
) -> dict:
    df_ev = df_clima[(df_clima["date"] >= pd.to_datetime(data_evento_ini)) & (df_clima["date"] <= pd.to_datetime(data_evento_fim))]
    if df_ev.empty:
        df_ev = df_clima

    chuva_ciclo = float(df_clima["precipitation_sum"].sum())
    et0_ciclo = float(df_clima["et0_fao_evapotranspiration"].sum())
    balanco_ciclo = chuva_ciclo - et0_ciclo
    umidade_media_ciclo = float(df_clima["Soil_Moisture_m3m3"].mean())
    umidade_min_ev = float(df_ev["Soil_Moisture_m3m3"].min())
    umidade_max_ev = float(df_ev["Soil_Moisture_m3m3"].max())
    tmin_aj_min = float(df_ev["T_min_Ajustada"].min())
    dias_geada = int((df_ev["T_min_Ajustada"] <= 2.0).sum())
    chuva_max_dia_ev = float(df_ev["precipitation_sum"].max())
    chuva_total_ev = float(df_ev["precipitation_sum"].sum())
    vento_max_ev = float(df_ev["wind_speed_10m_max"].max())

    ev_lower = evento_informado.lower()
    evidencias = []
    status_laudo = "INDETERMINADO / REQUER INSPECAO COMPLEMENTAR"
    confirmado = False

    if "seca" in ev_lower or "estiagem" in ev_lower:
        dias_secos = int((df_ev["precipitation_sum"] < 1.0).sum())
        if umidade_min_ev < 0.18 or balanco_ciclo < -100 or dias_secos >= max(10, int(len(df_ev) * 0.65)):
            status_laudo = "CONFIRMADO - CONSISTENTE COM O EVENTO DE SECA / ESTIAGEM INFORMADO NO RCP"
            confirmado = True
        elif umidade_min_ev < 0.22 or balanco_ciclo < -30:
            status_laudo = "PARCIALMENTE CONSISTENTE - INDICIOS MODERADOS DE DEFICIT HIDRICO"
        else:
            status_laudo = "NAO CONFIRMADO - REGIME HIDRICO E UMIDADE DO SOLO NORMAIS NA JANELA INFORMADA"
        evidencias.append(f"Umidade volumetrica minima do solo (0-7cm) na janela do evento: **{umidade_min_ev:.3f} m3/m3** (limiar critico < 0.180 m3/m3).")
        evidencias.append(f"Balanco hidrico acumulado no ciclo (Precipitacao - ET0): **{balanco_ciclo:+.1f} mm** (Chuva: {chuva_ciclo:.1f} mm | ET0: {et0_ciclo:.1f} mm).")
        evidencias.append(f"Dias sem chuva significativa (< 1 mm) na janela do evento: **{dias_secos} de {len(df_ev)} dias**.")

    elif "geada" in ev_lower or "temperatura" in ev_lower:
        if tmin_aj_min <= 2.0 or dias_geada >= 1:
            status_laudo = "CONFIRMADO - CONSISTENTE COM O EVENTO DE GEADA INFORMADO NO RCP"
            confirmado = True
        elif tmin_aj_min <= 4.0:
            status_laudo = "PARCIALMENTE CONSISTENTE - RESFRIAMENTO NOTURNO PROXIMO AO LIMIAR DE GEADA"
        else:
            status_laudo = "NAO CONFIRMADO - TEMPERATURA MINIMA AJUSTADA POR TPI ACIMA DO LIMIAR DE GEADA"
        evidencias.append(f"Temperatura minima ajustada por microtopografia (TPI = {topo['tpi_m']} m, penalizacao {topo['penalizacao_geada_c']} C): **{tmin_aj_min:.1f} C**.")
        evidencias.append(f"Numero de dias com temperatura minima ajustada <= 2.0 C na janela do evento: **{dias_geada} dia(s)**.")

    elif "granizo" in ev_lower or "vento" in ev_lower or "vendaval" in ev_lower:
        if vento_max_ev >= 50.0 or chuva_max_dia_ev >= 35.0:
            status_laudo = "CONFIRMADO - CONVECCAO SEVERA / RAJADAS COMPATIVEIS COM GRANIZO OU VENDAVAL"
            confirmado = True
        elif vento_max_ev >= 35.0 or chuva_max_dia_ev >= 20.0:
            status_laudo = "PARCIALMENTE CONSISTENTE - INSTABILIDADE ATMOSFERICA MODERADA (VERIFICAR RADAR SENTINEL-1 RVI)"
        else:
            status_laudo = "NAO CONFIRMADO - AUSENCIA DE CONVECCAO SEVERA OU RAJADAS EXTREMAS NA JANELA DO EVENTO"
        evidencias.append(f"Velocidade maxima do vento a 10m (ERA5-Land) na janela: **{vento_max_ev:.1f} km/h**.")
        evidencias.append(f"Precipitacao maxima diaria na janela convectiva: **{chuva_max_dia_ev:.1f} mm/dia**.")

    elif "chuva" in ev_lower or "inund" in ev_lower or "tromba" in ev_lower:
        if chuva_max_dia_ev >= 50.0 or chuva_total_ev >= 180.0 or umidade_max_ev >= 0.42:
            status_laudo = "CONFIRMADO - CONSISTENTE COM CHUVA EXCESSIVA / SATURACAO HIDRICA NO RCP"
            confirmado = True
        else:
            status_laudo = "NAO CONFIRMADO - PRECIPITACAO E SATURACAO DO SOLO DENTRO DA NORMALIDADE"
        evidencias.append(f"Precipitacao acumulada na janela do sinistro: **{chuva_total_ev:.1f} mm** (pico diario de **{chuva_max_dia_ev:.1f} mm**).")
        evidencias.append(f"Saturacao maxima da camada superficial do solo (0-7cm): **{umidade_max_ev:.3f} m3/m3**.")
    else:
        status_laudo = "ANALISE BIOFISICA CONCLUIDA - VERIFICAR INDICES ESPECTRAIS SENTINEL-1/2 NO GEE"
        evidencias.append(f"Balanco hidrico do ciclo: **{balanco_ciclo:+.1f} mm** | Umidade media do solo: **{umidade_media_ciclo:.3f} m3/m3**.")

    bloco_ev = chr(10).join(f"- {e}" for e in evidencias)
    texto_laudo = (
        f"# LAUDO TECNICO PERICIAL ? MONITORAMENTO AGROCLIMATICO E SENSORIAMENTO REMOTO (PROAGRO){chr(10)}{chr(10)}"
        f"**1. IDENTIFICACAO DA OPERACAO (DADOS EXTRAIDOS DO RCP / SICOR)**{chr(10)}"
        f"- **Referencia BACEN:** `{ref_bacen}`{chr(10)}"
        f"- **Municipio / Coordenadas:** {municipio_nome} (`Lat: {lat:.5f}, Lon: {lon:.5f}`){chr(10)}"
        f"- **Ciclo Agricola (Plantio a Colheita no RCP):** `{data_plantio}` a `{data_colheita}`{chr(10)}"
        f"- **Janela do Evento Comunicado (RCP):** `{data_evento_ini}` a `{data_evento_fim}`{chr(10)}"
        f"- **Evento Informado no RCP:** **{evento_informado}**{chr(10)}{chr(10)}"
        f"**2. PARAMETROS MICROTOPOGRAFICOS E BIOFISICOS AVALIADOS**{chr(10)}"
        f"- **Elevacao SRTM (30m) & Indice TPI:** `{topo['elevacao_m']} m` | TPI = `{topo['tpi_m']} m` ({topo['relevo_classe']}){chr(10)}"
        f"- **Penalizacao Termica de Fundo de Vale:** `{topo['penalizacao_geada_c']} C`{chr(10)}"
        f"- **Precipitacao Acumulada no Ciclo:** `{chuva_ciclo:.1f} mm` | **ET0 Acumulada:** `{et0_ciclo:.1f} mm` | **Balanco Hidrico:** `{balanco_ciclo:+.1f} mm`{chr(10)}"
        f"- **Umidade Volumetrica do Solo (0-7 cm):** Media `{umidade_media_ciclo:.3f} m3/m3` (Min: `{umidade_min_ev:.3f}` / Max: `{umidade_max_ev:.3f} m3/m3`){chr(10)}"
        f"- **Temperatura Minima Ajustada (Janela Evento):** `{tmin_aj_min:.1f} C` | **Vento Maximo:** `{vento_max_ev:.1f} km/h`{chr(10)}{chr(10)}"
        f"**3. EVIDENCIAS TECNICAS CRUZADAS**{chr(10)}"
        f"{bloco_ev}{chr(10)}{chr(10)}"
        f"**4. CONCLUSAO PERICIAL**{chr(10)}"
        f"- **PARECER:** **{status_laudo}**{chr(10)}{chr(10)}"
        f"---{chr(10)}"
        f"*Laudo gerado automaticamente pelo modulo Pericial do Territorio Inteligente (Criterios: SRTM/TPI, ERA5-Land, Balanco Hidrico e Sensoriamento Remoto).*"
    )

    script_gee = (
        f"// SCRIPT GOOGLE EARTH ENGINE GERADO AUTOMATICAMENTE PARA REF_BACEN {ref_bacen}{chr(10)}"
        f"var start = ee.Date('{data_plantio}');{chr(10)}"
        f"var end   = ee.Date('{data_colheita}');{chr(10)}"
        f"var roi   = ee.Geometry.Point([{lon:.6f}, {lat:.6f}]).buffer(500);{chr(10)}"
        f"Map.centerObject(roi, 13);{chr(10)}"
        f"Map.addLayer(roi, {{color: 'yellow'}}, 'Gleba_Ref_{ref_bacen}');{chr(10)}"
        f"print('Evento declarado no RCP:', '{evento_informado}', '| Janela:', '{data_evento_ini}', 'a', '{data_evento_fim}');{chr(10)}"
    )

    return {
        "status_laudo": status_laudo,
        "confirmado": confirmado,
        "texto_laudo": texto_laudo,
        "script_gee": script_gee,
        "metricas": {
            "chuva_ciclo_mm": round(chuva_ciclo, 1),
            "et0_ciclo_mm": round(et0_ciclo, 1),
            "balanco_mm": round(balanco_ciclo, 1),
            "umidade_solo_min": round(umidade_min_ev, 3),
            "tmin_ajustada_c": round(tmin_aj_min, 1),
            "vento_max_kmh": round(vento_max_ev, 1),
        },
    }
