# 🌎 Território Inteligente — Análise Socioambiental e Geoprocessamento

Plataforma modular desenvolvida em **Python** e integrada ao **QGIS** para diagnóstico territorial multidimensional de municípios brasileiros, cruzando indicadores econômicos, sociais, crédito rural e monitoramento ambiental.

## 📊 Estudos de Caso (Portfólio)

### 1. Ituporanga — SC (Sul / Agricultura Familiar e Horticultura)
![Portfólio Ituporanga](resultados/relatorios/portfolio_ituporanga.png)

### 2. Paragominas — PA (Amazônia Legal / Grãos e Monitoramento Ambiental)
![Portfólio Paragominas](resultados/relatorios/portfolio_paragominas.png)

## 🛠️ Arquitetura e Tecnologias

- **Coleta Econômica & Social (`src/coleta/ibge.py`):** Integração com APIs do IBGE (SIDRA e Malhas Territoriais) extraindo PIB setorial, Produção Agrícola Municipal (PAM), Censo Agropecuário e indicadores educacionais.
- **Crédito Rural & Seguro (`SQLite / SICOR`):** Pipeline ETL incremental com controle por hash (`SHA-256`) cruzando operações do Banco Central com relatórios de comprovação de perdas do Proagro (`RCP_BASICO` e `SICOR_COP_BASICO`).
- **Geoprocessamento Ambiental (`src/coleta/ambiental.py`):** Cruzamento espacial (`GeoPandas`) de focos de calor (INPE), polígonos de desmatamento (PRODES/TerraBrasilis) e balanço de carbono, com exportação em **GeoPackage (`.gpkg`)** para cartografia temática no **QGIS**.
- **Painel Web Interativo (`app.py`):** Aplicação **Streamlit** com filtro por **Ano Civil** e **Ano-Safra** (mês inicial e final).
