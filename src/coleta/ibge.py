import json
from pathlib import Path
import pandas as pd
import requests

BASE_LOCALIDADES = "https://servicodados." + "ibge.gov.br/api/v1/localidades"
BASE_SIDRA = "https://apisidra." + "ibge.gov.br/values"

def buscar_municipio_por_nome(nome: str, uf: str = None) -> pd.DataFrame:
    resp = requests.get(f"{BASE_LOCALIDADES}/municipios", timeout=30)
    resp.raise_for_status()
    municipios = resp.json()

    termo = nome.strip().lower()
    resultados = []

    for m in municipios:
        nome_mun = m.get("nome", "").lower()
        micro = m.get("microrregiao")
        if micro and micro.get("mesorregiao"):
            uf_info = micro["mesorregiao"]["UF"]
            meso_nome = micro["mesorregiao"]["nome"]
            micro_nome = micro["nome"]
        else:
            reg_imediata = m.get("regiao-imediata") or {}
            reg_inter = reg_imediata.get("regiao-intermediaria") or {}
            uf_info = reg_inter.get("UF") or {}
            meso_nome = reg_inter.get("nome")
            micro_nome = reg_imediata.get("nome")

        sigla_uf = uf_info.get("sigla", "")

        if termo in nome_mun and (uf is None or sigla_uf.upper() == uf.upper()):
            resultados.append({
                "codigo_ibge": str(m["id"]),
                "municipio": m["nome"],
                "uf": sigla_uf,
                "estado": uf_info.get("nome"),
                "mesorregiao": meso_nome,
                "microrregiao": micro_nome,
            })

    return pd.DataFrame(resultados)

def coletar_pib_municipal(codigo_ibge: str):
    url = f"{BASE_SIDRA}/t/5938/n6/{codigo_ibge}/v/37/p/all?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados_brutos = resp.json()

    df = pd.DataFrame(dados_brutos[1:])
    df_limpo = df[["D1C", "D1N", "D3N", "V", "MN"]].rename(columns={
        "D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "V": "pib_corrente", "MN": "unidade"
    })
    df_limpo["pib_corrente"] = pd.to_numeric(df_limpo["pib_corrente"], errors="coerce")
    return df_limpo, dados_brutos

def coletar_pam_municipal(codigo_ibge: str, ultimos_anos: int = 5):
    url = f"{BASE_SIDRA}/t/5457/n6/{codigo_ibge}/v/215,216/p/last%20{ultimos_anos}/c782/all?formato=json"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    dados_brutos = resp.json()

    df = pd.DataFrame(dados_brutos[1:])
    df_limpo = df[["D1C", "D1N", "D3N", "D4N", "D2N", "V", "MN"]].rename(columns={
        "D1C": "codigo_ibge", "D1N": "municipio_uf", "D3N": "ano", "D4N": "produto",
        "D2N": "variavel", "V": "valor", "MN": "unidade"
    })
    df_limpo["valor"] = pd.to_numeric(df_limpo["valor"], errors="coerce")
    df_limpo = df_limpo.dropna(subset=["valor"])
    return df_limpo, dados_brutos

def executar_pipeline_municipio(codigo_ibge: str, prefixo_arquivo: str, pasta_raiz: Path = None):
    if pasta_raiz is None:
        pasta_raiz = Path(__file__).resolve().parents[2]

    pasta_originais = pasta_raiz / "dados" / "originais"
    pasta_processados = pasta_raiz / "dados" / "processados"
    pasta_originais.mkdir(parents=True, exist_ok=True)
    pasta_processados.mkdir(parents=True, exist_ok=True)

    df_pib, json_pib = coletar_pib_municipal(codigo_ibge)
    df_pam, json_pam = coletar_pam_municipal(codigo_ibge)

    with open(pasta_originais / f"{prefixo_arquivo}_pib_sidra.json", "w", encoding="utf-8") as f:
        json.dump(json_pib, f, ensure_ascii=False, indent=4)

    with open(pasta_originais / f"{prefixo_arquivo}_pam_sidra.json", "w", encoding="utf-8") as f:
        json.dump(json_pam, f, ensure_ascii=False, indent=4)

    df_pib.to_csv(pasta_processados / f"{prefixo_arquivo}_pib.csv", index=False, encoding="utf-8-sig")
    df_pam.to_csv(pasta_processados / f"{prefixo_arquivo}_pam.csv", index=False, encoding="utf-8-sig")

    print(f"[OK] Dados de {prefixo_arquivo} ({codigo_ibge}) salvos com sucesso!")
    return df_pib, df_pam
