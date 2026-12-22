from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

BASE_MALHAS = "https://servicodados." + "ibge.gov.br/api/v3/malhas"
URL_QUEIMADAS_INPE = "https://dataserver-coids." + "inpe.br/queimadas/queimadas/focos/csv/mensal/Brasil"
URL_TERRABRASILIS_WFS = "https://terrabrasilis." + "dpi.inpe.br/geoserver/prodes-legal-amz/ows"

def obter_geometria_municipio(codigo_ibge: str) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(f"{BASE_MALHAS}/municipios/{codigo_ibge}?formato=application/vnd.geo+json")
    return gdf.set_crs(epsg=4326) if gdf.crs is None else gdf.to_crs(epsg=4326)

def coletar_focos_queimadas_municipio(codigo_ibge: str, ano: int = 2025, mes: int = 8) -> gpd.GeoDataFrame:
    gdf_mun = obter_geometria_municipio(codigo_ibge)
    url = f"{URL_QUEIMADAS_INPE}/focos_mensal_br_{ano}{mes:02d}.csv"
    df = pd.read_csv(url)
    cols_lower = {c.lower(): c for c in df.columns}
    col_lat = cols_lower.get("lat") or cols_lower.get("latitude")
    col_lon = cols_lower.get("lon") or cols_lower.get("longitude")
    gdf_focos = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df[col_lon], df[col_lat]), crs="EPSG:4326")
    focos_mun = gpd.sjoin(gdf_focos, gdf_mun[["geometry"]], how="inner", predicate="within")
    return focos_mun.drop(columns=["index_right"], errors="ignore")

def coletar_desmatamento_prodes_wfs(codigo_ibge: str, ano_inicio: int = 2020) -> gpd.GeoDataFrame:
    gdf_mun = obter_geometria_municipio(codigo_ibge)
    minx, miny, maxx, maxy = gdf_mun.total_bounds
    params = {
        "service": "WFS", "version": "2.0.0", "request": "GetFeature",
        "typeName": "prodes-legal-amz:yearly_deforestation", "outputFormat": "application/json",
        "bbox": f"{miny},{minx},{maxy},{maxx},urn:ogc:def:crs:EPSG::4326", "count": 2000,
    }
    try:
        resp = requests.get(URL_TERRABRASILIS_WFS, params=params, timeout=45)
        if not resp.ok:
            return gpd.GeoDataFrame()
        gdf_prodes = gpd.read_file(resp.text)
        if gdf_prodes.empty:
            return gdf_prodes
        gdf_recorte = gpd.overlay(gdf_prodes.to_crs(epsg=4326), gdf_mun[["geometry"]], how="intersection")
        if "year" in gdf_recorte.columns:
            gdf_recorte["year"] = pd.to_numeric(gdf_recorte["year"], errors="coerce")
            gdf_recorte = gdf_recorte[gdf_recorte["year"] >= ano_inicio]
        gdf_recorte["area_desmat_ha"] = gdf_recorte.to_crs(epsg=5880).geometry.area / 10_000
        return gdf_recorte
    except Exception:
        return gpd.GeoDataFrame()

def calcular_uso_terra_e_carbono(codigo_ibge: str, pasta_dados: Path = None) -> pd.DataFrame:
    gdf_mun = obter_geometria_municipio(codigo_ibge)
    area_total_ha = float(gdf_mun.to_crs(epsg=5880).geometry.area.sum() / 10_000)
    url_pam = "https://apisidra." + f"ibge.gov.br/values/t/5457/n6/{codigo_ibge}/v/216/p/last%201/c782/0?formato=json"
    try:
        dados = requests.get(url_pam, timeout=20).json()
        area_lavoura_ha = float(pd.to_numeric(dados[1]["V"], errors="coerce") or 0)
    except Exception:
        area_lavoura_ha = 0.0
    area_rem_ha = max(area_total_ha - area_lavoura_ha, 0.0)
    return pd.DataFrame([
        {"Classe": "Área Territorial Total (IBGE)", "Area_ha": round(area_total_ha, 1), "Carbono_Estimado_tC": None},
        {"Classe": "Área Colhida Agrícola (PAM)", "Area_ha": round(area_lavoura_ha, 1), "Carbono_Estimado_tC": round(area_lavoura_ha * 5.0, 1)},
        {"Classe": "Demais Usos / Vegetação Remanescente (Est.)", "Area_ha": round(area_rem_ha, 1), "Carbono_Estimado_tC": round(area_rem_ha * 115.0, 1)},
    ])

def exportar_camada_ambiental_qgis(codigo_ibge: str, prefixo: str, gdf_focos: gpd.GeoDataFrame, pasta_raiz: Path = None) -> Path:
    if pasta_raiz is None:
        pasta_raiz = Path(__file__).resolve().parents[2]
    arquivo_gpkg = pasta_raiz / "gis" / f"{prefixo}_territorio.gpkg"
    arquivo_gpkg.parent.mkdir(parents=True, exist_ok=True)
    if not gdf_focos.empty:
        gdf_focos.to_file(arquivo_gpkg, layer="focos_queimadas", driver="GPKG")
    return arquivo_gpkg
