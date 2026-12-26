"""Gera o arquivo publico: sem nomes, sem CPF, sem poligonos."""
import math
import sqlite3
from pathlib import Path

import pandas as pd
import shapely

DB = Path("dados/sicor_local/sicor_territorio.db")
SAIDA = Path("dados/publico/rcp_publico.csv.gz")
K = ["n", "o"]
con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def chaves(df):
    for c in K:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=K)
    return df.astype({c: "int64" for c in K})


def data(s):
    t = s.astype(str).str.strip().str[:10]
    a = pd.to_datetime(t, format="%d/%m/%Y", errors="coerce")
    b = pd.to_datetime(t, format="%Y-%m-%d", errors="coerce")
    return a.fillna(b).dt.strftime("%Y-%m-%d")


print("Lendo RCP...")
rcp = chaves(pd.read_sql(
    'SELECT "#REF_BACEN" n, NU_ORDEM o, CD_EVENTO cd_evento, DT_INICIO_PLANTIO dt_plantio, '
    'DT_FIM_COLHEITA dt_colheita, DT_INICIO_EVENTO dt_ev_ini, DT_FIM_EVENTO dt_ev_fim '
    'FROM RCP_BASICO', con))
for c in ("dt_plantio", "dt_colheita", "dt_ev_ini", "dt_ev_fim"):
    rcp[c] = data(rcp[c])
rcp["cd_evento"] = pd.to_numeric(rcp["cd_evento"], errors="coerce").astype("Int64")
rcp = rcp.drop_duplicates()
alvo = pd.MultiIndex.from_frame(rcp[K].drop_duplicates())


def filtrar(sql):
    partes = []
    for bloco in pd.read_sql(sql, con, chunksize=100000):
        bloco = chaves(bloco)
        partes.append(bloco[pd.MultiIndex.from_frame(bloco[K]).isin(alvo)])
    return pd.concat(partes, ignore_index=True)


print("Lendo operacoes...")
ops = filtrar('SELECT "#REF_BACEN" n, NU_ORDEM o, REF_BACEN_EFETIVO ref_bacen, '
              'CD_IBGE_MUNICIPIO codigo_ibge FROM SICOR_COMPLEMENTO_OPERACAO_BASICA')

print("Lendo glebas (pode demorar)...")
tabelas = sorted((t for (t,) in con.execute(
    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'SICOR_GLEBAS_WKT%'")),
    reverse=True)
partes = []
for t in tabelas:
    for bloco in pd.read_sql(f'SELECT REF_BACEN n, NU_ORDEM o, NU_INDICE indice, '
                             f'GT_GEOMETRIA g FROM "{t}"', con, chunksize=50000):
        bloco = chaves(bloco)
        bloco = bloco[pd.MultiIndex.from_frame(bloco[K]).isin(alvo)].copy()
        formas = shapely.from_wkt(bloco.pop("g").to_numpy(), on_invalid="ignore")
        centro = shapely.centroid(formas)
        lat = pd.Series(shapely.get_y(centro), index=bloco.index)
        cos = lat.map(lambda v: math.cos(math.radians(v)))
        bloco["area_ha"] = (shapely.area(formas) * 111320 ** 2 * cos / 10000).round(2)
        bloco["lat"] = lat.round(2)  # aproximado, cerca de 1 km
        bloco["lon"] = pd.Series(shapely.get_x(centro), index=bloco.index).round(2)
        partes.append(bloco.dropna(subset=["lat", "lon"]))
glebas = pd.concat(partes, ignore_index=True).drop_duplicates(K + ["indice"])

final = rcp.merge(ops, on=K).merge(glebas, on=K).drop(columns=K + [])
for c in ("ref_bacen", "codigo_ibge", "indice"):
    final[c] = pd.to_numeric(final[c], errors="coerce").astype("Int64")
final = final.dropna(subset=["ref_bacen"])
nomes = dict((int(float(c)), n) for c, n in con.execute(
    'SELECT "#CODIGO_EVENTO", NOME_EVENTO FROM EVENTO_PROAGRO'))
final["evento_nome"] = final["cd_evento"].map(nomes)
final = final.sort_values(["ref_bacen", "indice"])

SAIDA.parent.mkdir(parents=True, exist_ok=True)
final.to_csv(SAIDA, index=False)
print("Operacoes:", final["ref_bacen"].nunique(), "| Linhas:", len(final))
print("Tamanho (MB):", round(SAIDA.stat().st_size / 1e6, 1))
print(final[final["ref_bacen"] == 20261470587].to_string(index=False))