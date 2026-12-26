"""Faixa de Producao Agricola Municipal (IBGE/PAM) na prancha."""
import pandas as pd

VERDE = "#1E352F"


def faixa_pam(fig, df_pam):
    for ax in fig.axes:
        if "Geodetic" in ax.get_ylabel():
            ax.set_ylabel("")
    largura, altura = fig.get_size_inches()
    extra = 0.28 * altura
    nova, corte = altura + extra, 0.535
    fig.set_size_inches(largura, nova)

    def novo_y(y):
        return (y * altura + (extra if y >= corte else 0)) / nova

    for ax in fig.axes:
        p = ax.get_position(original=True)
        ax.set_position([p.x0, novo_y(p.y0), p.width, p.height * altura / nova])
    for t in fig.texts:
        x, y = t.get_position()
        t.set_position((x, novo_y(y)))

    base = corte * altura / nova
    faixa = extra / nova

    def texto(y, conteudo, **estilo):
        fig.text(0.04, base + faixa * y, conteudo, **estilo)

    if df_pam is None or df_pam.empty:
        texto(0.5, "Produ\u00e7\u00e3o Agr\u00edcola Municipal: sem dados", fontsize=12, color=VERDE)
        return
    ano = df_pam["ano"].max()
    df = df_pam[(df_pam["ano"] == ano) & (df_pam["produto"] != "Total")].copy()
    df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
    texto(0.90, f"Produ\u00e7\u00e3o Agr\u00edcola Municipal - {ano}", fontsize=14,
          fontweight="bold", color=VERDE)
    texto(0.04, "Fonte: IBGE, Produ\u00e7\u00e3o Agr\u00edcola Municipal (tabela 5457)",
          fontsize=8, color="#555555")

    quadros = [(0.16, "Valor", 1000, "Valor da produ\u00e7\u00e3o (R$ milh\u00f5es)", "{:,.1f}"),
               (0.66, "rea colhida", 1, "\u00c1rea colhida (hectares)", "{:,.0f}")]
    for x0, filtro, divisor, titulo, formato in quadros:
        d = df[df["variavel"].str.contains(filtro)].dropna(subset=["valor"])
        d = d[d["valor"] > 0].nlargest(6, "valor").iloc[::-1]
        ax = fig.add_axes([x0, base + faixa * 0.16, 0.29, faixa * 0.62], facecolor="white")
        ax.set_title(titulo, fontsize=10, fontweight="bold")
        if d.empty:
            ax.text(0.5, 0.5, "Sem dados", ha="center", transform=ax.transAxes)
            ax.set_axis_off()
            continue
        nomes = [str(n)[:24] for n in d["produto"]]
        barras = ax.barh(nomes, d["valor"] / divisor, color="#2F6B4F")
        rotulos = [formato.format(v / divisor).replace(",", "X").replace(".", ",").replace("X", ".")
                   for v in d["valor"]]
        ax.bar_label(barras, labels=rotulos, padding=3, fontsize=8)
        ax.margins(x=0.18)
        ax.tick_params(labelsize=8)
        ax.set_xticks([])
        for lado in ("top", "right", "bottom"):
            ax.spines[lado].set_visible(False)
