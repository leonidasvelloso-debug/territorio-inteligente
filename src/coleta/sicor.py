import pandas as pd
import requests

BASE_OLINDA_SICOR = "https://olinda." + "bcb.gov.br/olinda/servico/SICOR/versao/v2/odata"

def coletar_custeio_municipio_produto(codigo_ibge: str, nome_municipio: str, ano_inicio: int = 2018):
    """Coleta custeio rural (MDCR/SICOR) filtrando pelo município e validando o código IBGE."""
    mun_upper = nome_municipio.strip().upper()
    params = {
        "$format": "json",
        "$filter": f"Municipio eq '{mun_upper}'"
    }
    resp = requests.get(f"{BASE_OLINDA_SICOR}/CusteioMunicipioProduto", params=params, timeout=60)
    if not resp.ok:
        raise RuntimeError(f"Erro {resp.status_code} na API BCB: {resp.text[:500]}")

    dados = resp.json()
    df = pd.DataFrame(dados.get("value", []))

    if not df.empty:
        # Garante que é exatamente o município pelo código IBGE (evita homônimos em outros estados)
        if "codIbge" in df.columns:
            df = df[df["codIbge"].astype(str) == str(codigo_ibge)].copy()

        # Limpa aspas extras que o BCB coloca em nomeProduto (ex: '"BOVINOS"')
        if "nomeProduto" in df.columns:
            df["nomeProduto"] = df["nomeProduto"].astype(str).str.strip('" ')

        for col in ["VlCusteio", "AreaCusteio", "AnoEmissao", "MesEmissao"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")

        if "AnoEmissao" in df.columns:
            df = df[df["AnoEmissao"] >= int(ano_inicio)].copy()

    return df, dados
