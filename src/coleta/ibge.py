import json
from pathlib import Path
import geopandas as gpd
import pandas as pd
import requests

BASE_LOCALIDADES = "https://servicodados." + "ibge.gov.br/api/v1/localidades"
BASE_MALHAS = "https://servicodados." + "ibge.gov.br/api/v3/malhas"
BASE_SIDRA = "https://apisidra." + "ibge.gov.br/values"

def buscar_municipio_por_nome(nome: str, uf: str = None) -> pd.DataFrame:
    resp = requests.get(f"{BASE_LOCALIDADES}/municipios", timeout=30)
    resp.raise_for_status()
    termo = nome.strip().lower()
    resultados = []
    for m in resp.json():
        micro = m.get("microrregiao")
        if micro and micro.get("mesorregiao"):
            uf_info = micro["mesorregiao"]["UF"]
            meso_nome, micro_nome = micro["mesorregiao"]["nome"], micro["nome"]
        else:
            reg_im = m.get("regiao-imediata") or {}
            reg_in = reg_im.get("regiao-intermediaria") or {}
            uf_info = reg_in.get("UF") or {}
            meso_nome, micro_nome = reg_in.get("nome"), reg_im.get("nome")
        sigla_uf = uf_info.get("sigla", "")
        if termo in m.get("nome", "").lower() and (uf is None or sigla_uf.upper() == uf.upper()):
            resultados.append({
                "codigo_ibge": str(m["id"]),
                "municipio": m["nome"],
                "uf": sigla_uf,
                "estado": uf_info.get("nome"),
                "mesorregiao": meso_nome,
                "microrregiao": micro_nome,
            })
    return pd.DataFrame(resultados)

def coletar_pib_municipal(codigo_ibge: str) -> pd.DataFrame:
    url = f"{BASE_SIDRA}/t/5938/n6/{codigo_ibge}/v/37/p/all?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    df = pd.DataFrame(dados[1:])[["D1C", "D1N", "D3N", "V", "MN"]].rename(
        columns={"D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "V": "pib_corrente", "MN": "unidade"}
    )
    df["pib_corrente"] = pd.to_numeric(df["pib_corrente"], errors="coerce")
    return df

def coletar_pib_setorial(codigo_ibge: str) -> pd.DataFrame:
    url = f"{BASE_SIDRA}/t/5938/n6/{codigo_ibge}/v/513,517,6575,525/p/last%205?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    df = pd.DataFrame(dados[1:])[["D1C", "D1N", "D3N", "D2C", "D2N", "V"]].rename(
        columns={"D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "D2C": "cod_var", "D2N": "setor", "V": "valor_mil_rs"}
    )
    df["valor_mil_rs"] = pd.to_numeric(df["valor_mil_rs"], errors="coerce")
    df = df.dropna(subset=["valor_mil_rs"])
    if not df.empty:
        df = df[df["ano"] == df["ano"].max()].sort_values("valor_mil_rs", ascending=False)
    return df

def coletar_pam_municipal(codigo_ibge: str, ultimos_anos: int = 5) -> pd.DataFrame:
    url = f"{BASE_SIDRA}/t/5457/n6/{codigo_ibge}/v/215,216/p/last%20{ultimos_anos}/c782/all?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    df = pd.DataFrame(dados[1:])[["D1C", "D1N", "D3N", "D4N", "D2N", "V", "MN"]].rename(
        columns={"D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "D4N": "produto", "D2N": "variavel", "V": "valor", "MN": "unidade"}
    )
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    return df.dropna(subset=["valor"])

def coletar_censo_agro_resumo(codigo_ibge: str) -> pd.DataFrame:
    url = f"{BASE_SIDRA}/t/6878/n6/{codigo_ibge}/v/183,184/p/2017?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    df = pd.DataFrame(dados[1:])[["D1C", "D1N", "D3N", "D2N", "V", "MN"]].rename(
        columns={"D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "D2N": "indicador", "V": "valor", "MN": "unidade"}
    )
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    return df

def coletar_educacao_municipio(codigo_ibge: str) -> pd.DataFrame:
    url = f"{BASE_SIDRA}/t/9543/n6/{codigo_ibge}/v/2513/p/2022/c2/6794/c287/100362?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados = resp.json()
    df = pd.DataFrame(dados[1:])[["D1C", "D1N", "D3N", "D2N", "V", "MN"]].rename(
        columns={"D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "D2N": "indicador", "V": "valor", "MN": "unidade"}
    )
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    return df

def exportar_geopackage_municipio(codigo_ibge: str, prefixo: str, atributos: dict, pasta_raiz: Path = None) -> Path:
    if pasta_raiz is None:
        pasta_raiz = Path(__file__).resolve().parents[2]
    pasta_gis = pasta_raiz / "gis"
    pasta_gis.mkdir(parents=True, exist_ok=True)
    gdf = gpd.read_file(f"{BASE_MALHAS}/municipios/{codigo_ibge}?formato=application/vnd.geo+json")
    for k, v in atributos.items():
        gdf[k] = v
    arquivo_gpkg = pasta_gis / f"{prefixo}_territorio.gpkg"
    gdf.to_file(arquivo_gpkg, layer="indicadores_municipais", driver="GPKG")
    return arquivo_gpkg
