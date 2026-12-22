import hashlib
import logging
import os
import shutil
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import requests

# Caminhos adaptados para a estrutura do Território Inteligente
RAIZ_PROJETO = Path(__file__).resolve().parents[2]
BASE_DIR = RAIZ_PROJETO / "dados" / "sicor_local"
DB_PATH = BASE_DIR / "sicor_territorio.db"
DOWNLOAD_DIR = BASE_DIR / "DOWNLOADS"
LOG_DIR = BASE_DIR / "LOGS"

BASE_URL = "https://www.bcb." + "gov.br/htms/sicor/"

def montar_catalogo_arquivos(anos=(2023, 2024, 2025, 2026), incluir_glebas=False, incluir_mutuarios=False):
    """Monta o dicionário de URLs do SICOR/Proagro de forma modular."""
    arquivos = {
        "RCP_BASICO": BASE_URL + "DadosBrutos/SICOR_RCP_BASICO.gz",
        "SICOR_COMPLEMENTO_RCP": BASE_URL + "DadosBrutos/SICOR_COMPLEMENTO_RCP.gz",
        "SICOR_COP_BASICO": BASE_URL + "DadosBrutos/SICOR_COP_BASICO.gz",
        "SICOR_COMPLEMENTO_COP": BASE_URL + "DadosBrutos/SICOR_COMPLEMENTO_COP.gz",
        "SICOR_COMPLEMENTO_OPERACAO_BASICA": BASE_URL + "DadosBrutos/SICOR_COMPLEMENTO_OPERACAO_BASICA.gz",
        "EVENTO_PROAGRO": BASE_URL + "EventoProagro.csv",
        "EMPREENDIMENTO": BASE_URL + "Empreendimento.csv",
        "MUNICIPIOS_SICOR": BASE_URL + "MunicipiosSicor.csv",
        "SICOR_LISTA_IFS": BASE_URL + "DadosBrutos/SICOR_LISTA_IFS.csv",
        "SICOR_PARCELAS_PROAGRO": BASE_URL + "DadosBrutos/SICOR_PARCELAS_PROAGRO.gz",
    }

    if incluir_mutuarios:
        arquivos["SICOR_MUTUARIOS"] = BASE_URL + "DadosBrutos/SICOR_MUTUARIOS.gz"

    for ano in anos:
        arquivos[f"SICOR_OPERACAO_BASICA_ESTADO_{ano}"] = (
            BASE_URL + f"DadosBrutos/SICOR_OPERACAO_BASICA_ESTADO_{ano}.gz"
        )
        if incluir_glebas:
            arquivos[f"SICOR_GLEBAS_WKT_{ano}"] = (
                BASE_URL + f"DadosBrutos/sicor_glebas_wkt_{ano}.gz"
            )

    return arquivos


PREFIXO_ANUAL = "SICOR_OPERACAO_BASICA_ESTADO_"
TABELA_ANUAL = "SICOR_OPERACAO_BASICA_ESTADO"


def agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def identificador(nome):
    if not nome.replace("_", "").isalnum():
        raise ValueError(f"Identificador invalido: {nome}")
    return '"' + nome + '"'


def tabela_destino(nome):
    return TABELA_ANUAL if nome.startswith(PREFIXO_ANUAL) else nome


def tabela_existe(conn, tabela):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabela,)
    ).fetchone() is not None


def preparar_controle(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS CONTROLE_CARGA (
        ID INTEGER PRIMARY KEY AUTOINCREMENT,
        TABELA TEXT, ARQUIVO TEXT, DATA_CARGA TEXT,
        REGISTROS INTEGER, STATUS TEXT, OBSERVACAO TEXT,
        ETAG TEXT, LAST_MODIFIED TEXT, CONTENT_LENGTH INTEGER,
        HASH_SHA256 TEXT
    )""")
    existentes = {r[1] for r in conn.execute("PRAGMA table_info(CONTROLE_CARGA)")}
    for coluna, tipo in (
        ("ETAG", "TEXT"), ("LAST_MODIFIED", "TEXT"),
        ("CONTENT_LENGTH", "INTEGER"), ("HASH_SHA256", "TEXT")
    ):
        if coluna not in existentes:
            conn.execute(f"ALTER TABLE CONTROLE_CARGA ADD COLUMN {coluna} {tipo}")
    conn.execute("CREATE INDEX IF NOT EXISTS IDX_CONTROLE_CARGA_ARQUIVO_STATUS ON CONTROLE_CARGA(ARQUIVO, STATUS, ID)")
    conn.commit()


def ultima_carga(conn, nome):
    return conn.execute("""SELECT ETAG, LAST_MODIFIED, CONTENT_LENGTH, HASH_SHA256
        FROM CONTROLE_CARGA
        WHERE ARQUIVO=? AND STATUS='SUCESSO'
        ORDER BY ID DESC LIMIT 1""", (nome,)).fetchone()


def registrar(conn, nome, status, registros=0, observacao="", metadados=None):
    metadados = metadados or {}
    conn.execute("""INSERT INTO CONTROLE_CARGA
        (TABELA, ARQUIVO, DATA_CARGA, REGISTROS, STATUS, OBSERVACAO,
         ETAG, LAST_MODIFIED, CONTENT_LENGTH, HASH_SHA256)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
        tabela_destino(nome), nome, agora(), registros, status, observacao[:2000],
        metadados.get("etag"), metadados.get("last_modified"),
        metadados.get("content_length"), metadados.get("sha256")
    ))
    conn.commit()


def limpar_downloads_antigos():
    limite = datetime.now().date() - timedelta(days=7)
    for pasta in DOWNLOAD_DIR.iterdir():
        if pasta.is_dir():
            try:
                if datetime.strptime(pasta.name, "%Y-%m-%d").date() < limite:
                    shutil.rmtree(pasta)
            except ValueError:
                continue


def metadados_resposta(resposta, hash_arquivo=None):
    tamanho = resposta.headers.get("Content-Length")
    return {
        "etag": resposta.headers.get("ETag"),
        "last_modified": resposta.headers.get("Last-Modified"),
        "content_length": int(tamanho) if tamanho and tamanho.isdigit() else None,
        "sha256": hash_arquivo,
    }


def baixar_se_modificado(sessao, conn, nome, url, pasta_dia):
    anterior = ultima_carga(conn, nome)
    destino_tabela = tabela_destino(nome)
    pode_pular = anterior is not None and tabela_existe(conn, destino_tabela)
    if pode_pular and nome.startswith(PREFIXO_ANUAL):
        ano = nome[len(PREFIXO_ANUAL):]
        colunas = {r[1] for r in conn.execute(f"PRAGMA table_info({identificador(destino_tabela)})")}
        pode_pular = "ANO_ORIGEM" in colunas and conn.execute(
            f"SELECT 1 FROM {identificador(destino_tabela)} WHERE ANO_ORIGEM=? LIMIT 1", (ano,)
        ).fetchone() is not None

    headers = {}
    if pode_pular:
        if anterior[0]:
            headers["If-None-Match"] = anterior[0]
        if anterior[1]:
            headers["If-Modified-Since"] = anterior[1]

    with sessao.get(url, headers=headers, stream=True, timeout=(30, 600)) as resposta:
        if resposta.status_code == 304:
            if not pode_pular:
                raise RuntimeError("Servidor retornou 304 sem base local valida")
            return None, dict(zip(("etag", "last_modified", "content_length", "sha256"), anterior)), "HTTP 304"
        resposta.raise_for_status()
        metadados = metadados_resposta(resposta)
        nome_fisico = Path(urlparse(url).path).name
        destino = pasta_dia / nome_fisico
        temporario = pasta_dia / (nome_fisico + ".part")
        sha = hashlib.sha256()
        try:
            with temporario.open("wb") as arquivo:
                for bloco in resposta.iter_content(chunk_size=1024 * 1024):
                    if bloco:
                        arquivo.write(bloco)
                        sha.update(bloco)
            metadados["sha256"] = sha.hexdigest()
            if pode_pular and anterior[3] and anterior[3] == metadados["sha256"]:
                temporario.unlink()
                return None, metadados, "SHA-256 identico"
            os.replace(temporario, destino)
            return destino, metadados, "Conteudo novo ou sem hash anterior"
        finally:
            temporario.unlink(missing_ok=True)


def carregar_dataframe(arquivo):
    parametros = {
        "compression": "gzip" if arquivo.suffix.lower() == ".gz" else None,
        "encoding": "latin-1",
        "low_memory": False,
    }
    try:
        return pd.read_csv(arquivo, sep=";", **parametros)
    except pd.errors.ParserError:
        return pd.read_csv(arquivo, sep=",", **parametros)


def importar_tabela(conn, nome, arquivo):
    tabela = tabela_destino(nome)
    df = carregar_dataframe(arquivo)
    df.columns = [str(c).lstrip("#").strip() for c in df.columns]
    if nome.startswith(PREFIXO_ANUAL):
        df["ANO_ORIGEM"] = nome[len(PREFIXO_ANUAL):]
    df["DATA_CARGA"] = agora()
    quantidade = len(df)
    estagio = "STG" + uuid.uuid4().hex
    try:
        df.to_sql(estagio, conn, if_exists="fail", index=False, chunksize=10000)
        cols_novas = [r[1] for r in conn.execute(f"PRAGMA table_info({identificador(estagio)})")]
        conn.execute("BEGIN IMMEDIATE")
        if tabela == TABELA_ANUAL and tabela_existe(conn, tabela):
            cols_atuais = [r[1] for r in conn.execute(f"PRAGMA table_info({identificador(tabela)})")]
            if set(cols_atuais) != set(cols_novas):
                raise RuntimeError(
                    "Esquema da tabela anual difere do arquivo. "
                    "Carga interrompida para proteger os outros anos. "
                    f"Atuais={cols_atuais}; Novas={cols_novas}"
                )
            ano = nome[len(PREFIXO_ANUAL):]
            conn.execute(f"DELETE FROM {identificador(tabela)} WHERE ANO_ORIGEM=?", (ano,))
            lista = ", ".join(identificador(c) for c in cols_novas)
            conn.execute(f"INSERT INTO {identificador(tabela)} ({lista}) "
                         f"SELECT {lista} FROM {identificador(estagio)}")
            conn.execute(f"DROP TABLE {identificador(estagio)}")
        else:
            if tabela_existe(conn, tabela):
                conn.execute(f"DROP TABLE {identificador(tabela)}")
            conn.execute(f"ALTER TABLE {identificador(estagio)} RENAME TO {identificador(tabela)}")
        conn.commit()
        return quantidade
    except Exception:
        conn.rollback()
        if tabela_existe(conn, estagio):
            conn.execute(f"DROP TABLE {identificador(estagio)}")
            conn.commit()
        raise


def executar(anos=(2023, 2024, 2025, 2026), incluir_glebas=False, incluir_mutuarios=False):
    data_exec = datetime.now()
    pasta_dia = DOWNLOAD_DIR / data_exec.strftime("%Y-%m-%d")

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    pasta_dia.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        filename=LOG_DIR / f"{data_exec:%Y-%m-%d}.log",
        level=logging.INFO,
        format="%(asctime)s - %(levelname)s - %(message)s",
        encoding="utf-8",
        force=True,
    )

    arquivos = montar_catalogo_arquivos(
        anos=anos,
        incluir_glebas=incluir_glebas,
        incluir_mutuarios=incluir_mutuarios,
    )

    contagem = {"SUCESSO": 0, "SEM_ALTERACAO": 0, "ERRO": 0}
    with sqlite3.connect(DB_PATH, timeout=60) as conn, requests.Session() as sessao:
        preparar_controle(conn)
        limpar_downloads_antigos()
        logging.info("INICIO DA CARGA INCREMENTAL SICOR")
        for nome, url in arquivos.items():
            print(f"Processando {nome}...")
            try:
                arquivo, meta, motivo = baixar_se_modificado(sessao, conn, nome, url, pasta_dia)
                if arquivo is None:
                    registrar(conn, nome, "SEM_ALTERACAO", observacao=motivo, metadados=meta)
                    contagem["SEM_ALTERACAO"] += 1
                    logging.info("%s: SEM_ALTERACAO (%s)", nome, motivo)
                    continue
                quantidade = importar_tabela(conn, nome, arquivo)
                registrar(conn, nome, "SUCESSO", registros=quantidade,
                          observacao=motivo, metadados=meta)
                contagem["SUCESSO"] += 1
                logging.info("%s: SUCESSO (%d registros)", nome, quantidade)
            except Exception as erro:
                conn.rollback()
                contagem["ERRO"] += 1
                logging.exception("Erro em %s", nome)
                registrar(conn, nome, "ERRO", observacao=str(erro))
        logging.info("FIM: %s", contagem)

    print("Resumo da carga:", contagem)
    print("Banco SQLite salvo em:", DB_PATH)
    return contagem


if __name__ == "__main__":
    executar(anos=(2024, 2025, 2026), incluir_glebas=False)
