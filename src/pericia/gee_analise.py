"""Indicadores do Google Earth Engine por gleba: ciclo, evento e curva NDVI."""
import base64
import io
from datetime import date, timedelta

PROJETO = "axial-glow-494117-u3"
ANOS_NORMAL = 5


def _dia(texto):
    return date.fromisoformat(texto)


def _s2(ee, gleba, inicio, fim):
    def indices(img):
        scl = img.select("SCL")
        limpo = scl.eq(4).Or(scl.eq(5)).Or(scl.eq(6)).Or(scl.eq(7))
        r = img.divide(10000)
        ndvi = r.normalizedDifference(["B8", "B4"]).rename("NDVI")
        bsi = r.expression("((s+r)-(n+b))/((s+r)+(n+b))", {
            "s": r.select("B11"), "r": r.select("B4"),
            "n": r.select("B8"), "b": r.select("B2")}).rename("BSI")
        base = ndvi.addBands(bsi).updateMask(limpo)
        arg = {"geometry": gleba, "scale": 10, "maxPixels": 1e9}
        media = base.reduceRegion(reducer=ee.Reducer.mean(), **arg)
        validos = limpo.rename("v").reduceRegion(reducer=ee.Reducer.mean(), **arg)
        return ee.Feature(None, media.combine(validos)).set(
            "data", img.date().format("YYYY-MM-dd"))

    col = (ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
           .filterBounds(gleba).filterDate(inicio, fim).map(indices))
    return [f["properties"] for f in col.getInfo()["features"]]


def serie_ndvi(ee, gleba, inicio, fim):
    """Uma observacao por data, com pelo menos 60% da gleba sem nuvem."""
    dias = {}
    for p in _s2(ee, gleba, inicio.isoformat(), fim.isoformat()):
        if p.get("NDVI") is not None and p.get("v", 0) >= 0.6:
            dias.setdefault(p["data"], []).append((p["NDVI"], p["BSI"]))
    return [(_dia(d), sum(x[0] for x in v) / len(v), sum(x[1] for x in v) / len(v))
            for d, v in sorted(dias.items())]


def clima(ee, ponto, inicio, fim):
    """Clima no ponto central; fim exclusivo."""
    n = (fim - inicio).days
    ini, end = ee.Date(inicio.isoformat()), ee.Date(fim.isoformat())
    era = ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR").filterDate(ini, end)
    chirps = ee.ImageCollection("UCSB-CHG/CHIRPS/DAILY").select("precipitation")

    def no_ponto(img, escala):
        return img.reduceRegion(ee.Reducer.first(), ponto, escala)

    def derivados(i):
        t = i.select("temperature_2m").subtract(273.15)
        td = i.select("dewpoint_temperature_2m").subtract(273.15)
        ur = i.expression("100*exp(17.27*d/(d+237.3))/exp(17.27*t/(t+237.3))",
                          {"t": t, "d": td}).rename("ur")
        vento = i.select("u_component_of_wind_10m").hypot(
            i.select("v_component_of_wind_10m")).rename("vento")
        amp = i.select("temperature_2m_max").subtract(
            i.select("temperature_2m_min")).rename("amp")
        return t.rename("tmed").addBands([
            i.select("temperature_2m_min").subtract(273.15).rename("tmin"),
            ur, vento, amp])

    d = era.map(derivados)
    pedido = {"dias_era": era.size(),
              "dias_chuva": chirps.filterDate(ini, end).size()}
    pedido["era"] = ee.Algorithms.If(era.size().gt(0), no_ponto(
        d.select(["tmed", "ur"]).mean()
        .addBands(d.select("tmin").min())
        .addBands(d.select(["vento", "amp"]).max()), 11132), {})
    pedido["chuva"] = ee.Algorithms.If(
        chirps.filterDate(ini, end).size().gt(0),
        no_ponto(chirps.filterDate(ini, end).sum(), 5566), {})
    for a in range(1, ANOS_NORMAL + 1):
        i0 = ini.advance(-a, "year")
        pedido[f"n{a}"] = no_ponto(
            chirps.filterDate(i0, i0.advance(n, "day")).sum(), 5566)
    r = ee.Dictionary(pedido).getInfo()

    saida = dict(r["era"] or {})
    saida["cobertura"] = f"ERA5 {r['dias_era']}/{n} dias; CHIRPS {r['dias_chuva']}/{n} dias"
    if r["dias_chuva"] == n:
        saida["chuva"] = (r["chuva"] or {}).get("precipitation")
        normais = [(r[f"n{a}"] or {}).get("precipitation") for a in range(1, ANOS_NORMAL + 1)]
        if saida["chuva"] is not None and all(x is not None for x in normais):
            saida["normal"] = sum(normais) / len(normais)
            if saida["normal"] > 0:
                saida["pct"] = 100 * saida["chuva"] / saida["normal"]
    return saida


def solo(ee, gleba):
    base = "OpenLandMap/SOL/SOL_{}-WFRACTION_USDA-3A1A1A_M/v02"
    img = (ee.Image(base.format("SAND")).select("b0").rename("areia")
           .addBands(ee.Image(base.format("CLAY")).select("b0").rename("argila")))
    return img.reduceRegion(ee.Reducer.mean(), gleba.centroid(1).buffer(250), 250).getInfo()


def _f(v, casas=1):
    return "sem dado" if v is None else f"{v:.{casas}f}"


def _media(serie, inicio, fim, col=1):
    v = [s[col] for s in serie if inicio <= s[0] < fim]
    return (sum(v) / len(v), min(v), max(v), len(v)) if v else (None, None, None, 0)


def grafico(serie, ev_ini, ev_fim):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    fig, ax = plt.subplots(figsize=(9, 3.2), dpi=110)
    ax.plot([s[0] for s in serie], [s[1] for s in serie], "o-", color="green")
    ax.axvspan(ev_ini, ev_fim, color="orange", alpha=0.25, label="Evento (RCP)")
    ax.set_ylabel("NDVI")
    ax.set_ylim(0, 1)
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return f"![Curva NDVI](data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()})"


def montar(serie, ciclo, evento, textura, ini, fim, ev_ini, ev_fim):
    """Texto do laudo; fim e ev_fim sao exclusivos."""
    dur = ev_fim - ev_ini
    c, e = _media(serie, ini, fim), _media(serie, ev_ini, ev_fim)
    antes = _media(serie, ev_ini - dur, ev_ini)
    depois = _media(serie, ev_fim, ev_fim + dur)
    linhas = [
        ("Imagens Sentinel-2 validas", str(c[3]), str(e[3])),
        ("NDVI medio", _f(c[0], 2), _f(e[0], 2)),
        ("NDVI minimo / maximo", f"{_f(c[1], 2)} / {_f(c[2], 2)}", f"{_f(e[1], 2)} / {_f(e[2], 2)}"),
        ("BSI medio", _f(_media(serie, ini, fim, 2)[0], 2), _f(_media(serie, ev_ini, ev_fim, 2)[0], 2))]
    for nome, chave in (("Chuva CHIRPS (mm)", "chuva"), ("Chuva normal, 5 anos (mm)", "normal"),
                        ("Chuva / normal (%)", "pct"), ("Temperatura media (C)", "tmed"),
                        ("Temperatura minima (C)", "tmin"), ("Umidade relativa (%)", "ur"),
                        ("Vento maximo da media diaria (m/s)", "vento"),
                        ("Amplitude termica maxima (C)", "amp")):
        linhas.append((nome, _f(ciclo.get(chave)), _f(evento.get(chave))))
    tabela = "\n".join(f"| {a} | {b} | {c_} |" for a, b, c_ in linhas)
    partes = [
        "### Sensoriamento remoto: ciclo x evento",
        f"| Indicador | Ciclo | Evento |\n|---|---|---|\n{tabela}",
        f"Cobertura no ciclo: {ciclo['cobertura']}. No evento: {evento['cobertura']}.",
        f"NDVI antes / durante / depois do evento: {_f(antes[0], 2)} ({antes[3]} img) / "
        f"{_f(e[0], 2)} ({e[3]} img) / {_f(depois[0], 2)} ({depois[3]} img).",
        "Variacoes de NDVI tambem decorrem do estagio da cultura e nao comprovam dano.",
        f"Solo (OpenLandMap): areia {_f(textura.get('areia'), 0)}%, argila {_f(textura.get('argila'), 0)}%."]
    partes.append(grafico(serie, ev_ini, ev_fim) if serie else "Curva NDVI: sem imagem sem nuvem.")
    return "\n\n".join(partes)


def secao_gee(forma, rcp):
    try:
        import ee
        from shapely.geometry import mapping
        ee.Initialize(project=PROJETO)
        gleba = ee.Geometry(mapping(forma))
        ponto = ee.Geometry.Point([forma.centroid.x, forma.centroid.y])
        um = timedelta(days=1)
        limite = date.today()
        ini, fim = _dia(rcp["dt_plantio"]), min(_dia(rcp["dt_colheita"]) + um, limite)
        ev_ini, ev_fim = _dia(rcp["dt_ev_ini"]), _dia(rcp["dt_ev_fim"]) + um
        if not (ini < fim and ev_ini < ev_fim):
            return "### Sensoriamento remoto\n\nDatas invalidas no RCP: analise nao realizada."
        dur = ev_fim - ev_ini
        serie = serie_ndvi(ee, gleba, min(ini, ev_ini - dur), max(fim, min(ev_fim + dur, limite)))
        return montar(serie, clima(ee, ponto, ini, fim), clima(ee, ponto, ev_ini, ev_fim),
                      solo(ee, gleba), ini, fim, ev_ini, ev_fim)
    except Exception as erro:
        return f"### Sensoriamento remoto\n\nNAO REALIZADO (Earth Engine): {erro}"