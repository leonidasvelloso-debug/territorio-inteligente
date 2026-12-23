# Territorio Inteligente ? Analise Socioambiental e Geoprocessamento

### ### [Acesse o Painel Interativo ao Vivo (Streamlit Web App)](https://territorio-inteligente-hbkkh6bnbxeehkzmxkjbtp.streamlit.app/)

Plataforma modular desenvolvida em **Python** e integrada ao **QGIS** para diagnostico territorial multidimensional de municipios brasileiros, cruzando indicadores economicos, sociais, credito rural e monitoramento ambiental.

## Estudos de Caso (Portfolio)

### 1. Ituporanga ? SC (Sul / Agricultura Familiar e Horticultura)
![Portfolio Ituporanga](resultados/relatorios/portfolio_ituporanga.png)

### 2. Paragominas ? PA (Amazonia Legal / Graos e Monitoramento Ambiental)
![Portfolio Paragominas](resultados/relatorios/portfolio_paragominas.png)

## Arquitetura e Tecnologias

- **Painel Web Interativo (`app.py`):** Aplicacao publicada no Streamlit Cloud com filtro por **Ano Civil** e **Ano-Safra** (mes inicial e final) e geracao sob demanda de pranchas visuais executivas (`PNG`).
- **Coleta Economica & Social (`src/coleta/ibge.py`):** Integracao resiliente com APIs do IBGE (SIDRA e Malhas Territoriais) extraindo PIB setorial, Producao Agricola Municipal (PAM), Censo Agropecuario e indicadores educacionais.
- **Credito Rural & Seguro (`SQLite / SICOR`):** Pipeline ETL incremental com controle por hash (`SHA-256`) processando mais de **24,6 milhoes de operacoes** do Banco Central e **860 mil acionamentos do Proagro (`RCP`)**.
- **Geoprocessamento Ambiental (`src/coleta/ambiental.py`):** Cruzamento espacial otimizado (`GeoPandas`) de focos de calor (INPE), poligonos de desmatamento (PRODES/TerraBrasilis) e balanco de carbono, com exportacao em **GeoPackage (`.gpkg`)** para cartografia tematica no **QGIS**.
