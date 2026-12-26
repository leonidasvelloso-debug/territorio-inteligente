"""Busca o RCP no banco local do Sicor pela referencia efetiva."""
import sqlite3
from contextlib import closing
from datetime import datetime

CAMPOS = {"dt_plantio": "DT_INICIO_PLANTIO", "dt_colheita": "DT_FIM_COLHEITA",
          "dt_ev_ini": "DT_INICIO_EVENTO", "dt_ev_fim": "DT_FIM_EVENTO",
          "cd_evento": "CD_EVENTO"}


def _inteiro(v):
    try:
        return str(int(float(v)))
    except (TypeError, ValueError):
        return ""


def _data(v):
    texto = str(v or "").strip()[:10]
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return ""


def buscar_no_banco(ref, raiz):
    db = raiz / "dados" / "sicor_local" / "sicor_territorio.db"
    if not db.exists():
        return None
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        ops = con.execute(
            'SELECT "#REF_BACEN" AS n, NU_ORDEM AS o, CD_IBGE_MUNICIPIO AS m '
            'FROM SICOR_COMPLEMENTO_OPERACAO_BASICA '
            'WHERE CAST(REF_BACEN_EFETIVO AS INTEGER) = ?', (ref,)).fetchall()
        achados = []
        for op in ops:
            for r in con.execute(
                    'SELECT * FROM RCP_BASICO WHERE CAST("#REF_BACEN" AS INTEGER) = ? '
                    'AND CAST(NU_ORDEM AS INTEGER) = ?', (int(op["n"]), int(op["o"]))):
                reg = {k: r[c] for k, c in CAMPOS.items()}
                reg = {k: (_inteiro(v) if k == "cd_evento" else _data(v)) for k, v in reg.items()}
                reg["codigo_ibge"] = _inteiro(op["m"])
                achados.append(reg)
        if not achados:
            return None
        nomes = {_inteiro(c): n for c, n in con.execute(
            'SELECT "#CODIGO_EVENTO", NOME_EVENTO FROM EVENTO_PROAGRO')}

    if any(a != achados[0] for a in achados):
        # RCPs divergentes: nao escolher sozinho
        return {"encontrado": False, "ref_bacen": str(ref), "evento_nome": "",
                "aviso": "Ha mais de um RCP com dados diferentes. Veja a Consulta RCP."}
    reg = achados[0]
    reg.update(encontrado=True, ref_bacen=str(ref), evento_nome=nomes.get(reg["cd_evento"], ""))
    return reg


def buscar_centro_gleba(ref, raiz):
    """Centro das glebas da operacao: (lat, lon, quantidade) ou None."""
    from shapely import wkt
    from shapely.ops import unary_union
    digitos = "".join(c for c in str(ref) if c.isdigit())
    db = raiz / "dados" / "sicor_local" / "sicor_territorio.db"
    if not digitos or not db.exists():
        return None
    formas = []
    with closing(sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)) as con:
        ops = con.execute(
            'SELECT "#REF_BACEN", NU_ORDEM FROM SICOR_COMPLEMENTO_OPERACAO_BASICA '
            'WHERE CAST(REF_BACEN_EFETIVO AS INTEGER) = ?', (int(digitos),)).fetchall()
        tabelas = [t for (t,) in con.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE 'SICOR_GLEBAS_WKT%' AND type='table'")]
        for numero, ordem in ops:
            for tabela in tabelas:
                for (texto,) in con.execute(
                        f'SELECT GT_GEOMETRIA FROM "{tabela}" WHERE CAST(REF_BACEN AS INTEGER) = ? '
                        'AND CAST(NU_ORDEM AS INTEGER) = ?', (int(numero), int(ordem))):
                    try:
                        formas.append(wkt.loads(texto).buffer(0))
                    except Exception:
                        pass
    formas = [f for f in formas if not f.is_empty]
    if not formas:
        return None
    centro = unary_union(formas).centroid
    return round(centro.y, 5), round(centro.x, 5), len(formas)
