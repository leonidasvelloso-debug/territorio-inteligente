from pathlib import Path
import matplotlib.pyplot as plt
from PIL import Image

def gerar_infografico_portfolio(
    municipio: str, uf: str, codigo_ibge: str, kpis: dict,
    df_setores, caminhos_mapas: list[Path], titulos_mapas: list[str], saida_png: Path,
):
    fig = plt.figure(figsize=(14, 17), facecolor="#F4F6F5")
    ax_header = fig.add_axes([0, 0.88, 1, 0.12], facecolor="#1E352F")
    ax_header.set_xticks([]); ax_header.set_yticks([])
    ax_header.text(0.04, 0.62, "Território Inteligente", color="white", fontsize=28, fontweight="bold", va="center")
    ax_header.text(0.04, 0.28, "Análise Socioeconômica, Crédito Rural e Geoprocessamento Ambiental", color="#A8C5BC", fontsize=13, va="center")
    ax_header.text(0.96, 0.62, "v1.0 • Portfólio", color="#D4E6DF", fontsize=12, fontweight="bold", ha="right", va="center")
    ax_header.text(0.96, 0.28, f"{municipio} — {uf} (IBGE: {codigo_ibge})", color="white", fontsize=13, ha="right", va="center")

    fig.text(0.04, 0.845, "Indicadores Territoriais Consolidados", fontsize=17, fontweight="bold", color="#1E352F")
    ax_kpi = fig.add_axes([0.04, 0.56, 0.45, 0.26], facecolor="white")
    ax_kpi.set_xticks([]); ax_kpi.set_yticks([])
    for s in ax_kpi.spines.values(): s.set_edgecolor("#D0D7D4")

    for idx, (rotulo, valor) in enumerate(list(kpis.items())[:6]):
        col, linha = idx % 2, idx // 2
        x, y = 0.05 + col * 0.49, 0.78 - linha * 0.30
        ax_kpi.text(x, y, rotulo, fontsize=9.5, color="#5A6B65", fontweight="bold")
        ax_kpi.text(x, y - 0.12, str(valor), fontsize=12, color="#1E352F", fontweight="bold")

    ax_graf = fig.add_axes([0.54, 0.56, 0.42, 0.26], facecolor="white")
    if df_setores is not None and not df_setores.empty:
        mapa_nomes = {"513": "Agropecuária", "517": "Indústria", "6575": "Serviços / Comércio", "525": "Adm. Pública"}
        nomes = [mapa_nomes.get(str(c), str(s)[:18]) for c, s in zip(df_setores["cod_var"], df_setores["setor"])]
        valores = (df_setores["valor_mil_rs"] / 1_000).tolist()
        ano_s = df_setores["ano"].iloc[0]
        ax_graf.barh(nomes[::-1], valores[::-1], color="#2D6A4F")
        ax_graf.set_title(f"Valor Adicionado por Setor — {ano_s} (R$ Milhões)", fontsize=10.5, fontweight="bold", color="#1E352F")
        ax_graf.grid(axis="x", linestyle="--", alpha=0.4)
        ax_graf.tick_params(labelsize=9)

    fig.text(0.04, 0.50, "Mapas Temáticos (QGIS + GeoPandas)", fontsize=17, fontweight="bold", color="#1E352F")
    fig.text(0.96, 0.50, "Cartografia Municipal", fontsize=11, color="#5A6B65", ha="right")

    largura_card, espaco = 0.215, 0.02
    for i in range(4):
        x0 = 0.04 + i * (largura_card + espaco)
        ax_m = fig.add_axes([x0, 0.16, largura_card, 0.31], facecolor="white")
        ax_m.set_xticks([]); ax_m.set_yticks([])
        for s in ax_m.spines.values(): s.set_edgecolor("#D0D7D4")
        titulo = titulos_mapas[i] if i < len(titulos_mapas) else f"Mapa {i+1}"
        if i < len(caminhos_mapas) and caminhos_mapas[i] and Path(caminhos_mapas[i]).exists():
            ax_m.imshow(Image.open(caminhos_mapas[i]))
        else:
            ax_m.text(0.5, 0.5, "Exportar PNG\nno QGIS", ha="center", va="center", color="#889993", fontsize=10)
        ax_m.set_xlabel(titulo, fontsize=10, fontweight="bold", color="#1E352F", labelpad=8)

    ax_footer = fig.add_axes([0, 0.05, 1, 0.06], facecolor="#1E352F")
    ax_footer.set_xticks([]); ax_footer.set_yticks([])
    ax_footer.text(0.04, 0.5, "GitHub: leonidasvelloso-debug / territorio-inteligente", color="white", fontsize=11, fontweight="bold", va="center")
    ax_footer.text(0.96, 0.5, "Leônidas Pompeu", color="#D4E6DF", fontsize=11, ha="right", va="center")
    fig.text(0.04, 0.025, "Fontes: IBGE (SIDRA / Malhas) • Banco Central do Brasil (SICOR / Proagro) • INPE (BDQueimadas / PRODES) • QGIS", fontsize=8.5, color="#5A6B65")

    saida_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(saida_png, dpi=200)
    plt.close(fig)
    return saida_png
