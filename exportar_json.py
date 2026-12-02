"""
Exporta los datos del Excel limpio a data/sellout.json para el dashboard.

Ejecutar cada vez que se agreguen datos nuevos al Excel:
    python exportar_json.py                      (pide la ruta del Excel)
    python exportar_json.py RUTA_AL_EXCEL.xlsx   (o se la pasas directo)
Luego subir data/sellout.json a GitHub — Vercel lo publica automáticamente.

Qué genera (data/sellout.json):
  - registros: detalle de venta real agregado por año, mes, país, cliente y línea
    [año, mes (0=enero..11=diciembre), país, cliente, línea, USD, unidades].
    Es lo que usa el dashboard para filtrar por cualquier combinación.
  - clientes: ficha de cada cliente (país, asesora, si está oculto).
  - reporte: qué clientes reportaron cada mes del año en curso (cumplimiento):
    "ok", "estimado" (mes rellenado con su promedio), "pendiente" o "na".
  - estimados: meses cliente estimados con su promedio [año, mes, cliente, USD].
  - notas: avisos que se muestran arriba del dashboard y se pasan a la IA.
  - (también se conservan los resúmenes anteriores: mensual, paises,
    mensual_paises, mensual_clientes — por compatibilidad).
"""
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------------------
# CONFIGURACIÓN — editar aquí cuando cambien clientes, asesoras o avisos
# ---------------------------------------------------------------------------

# Nombre corto que se muestra en el dashboard. Un cliente que no esté aquí
# aparece igual, con su nombre del Excel.
NOMBRES_MAP = {
    "FERRETERIA ESPINOZA S.A.": "F. Espinoza",
    "DISTRIBUIDORA EL PACIFICO S.A.": "El Pacífico",
    "MEGA LINEAS S.A.": "Mega Líneas",
    "HECTOR JOSE BALLADARES ABARCA": "Balladares",
    "ALMACENES BOU": "Bou",
    "DISTRIBUIDORA ARSA S.A.": "ARSA",
    "CORPORACION DIEK S.A. DE C.V.": "DIEK",
    "VIDUC S.A. DE C.V.": "VIDUC",
    "WAKO IMPORTACIONES": "Wako",
    "FERRETERIA JENNY, S.A.": "F. Jenny",
    "BINTER VENEZUELA": "Febeca (Binter)",
}

# Clientes que ya no son activos: SIGUEN sumando en los totales (por año, mes
# y país), pero NO aparecen en las vistas, filtros ni cumplimiento por cliente.
# Confirmado 2026-10: VIDUC (dejó de ser cliente en jul-2026) y F. Jenny (sin
# datos desde 2024).
CLIENTES_OCULTOS = {"VIDUC", "F. Jenny"}

# Asesora que reporta cada cliente (para la vista de cumplimiento).
ASESORAS = {
    "F. Espinoza": "Karol", "Wako": "Karol", "Febeca (Binter)": "Karol", "Brinks": "Karol",
    "ARSA": "Liza", "Balladares": "Liza", "Bou": "Liza", "DIEK": "Liza",
    "El Pacífico": "Mónica", "Mega Líneas": "Mónica",
}

# Clientes nuevos que todavía no tienen datos en el Excel pero ya deben
# reportar: (país, año, mes desde el que se esperan, 1=enero).
CLIENTES_SIN_DATOS = {
    "Brinks": ("VENEZUELA", 2026, 11),  # confirmado por Karol: reporta desde noviembre 2026
}

# Avisos que se muestran arriba del dashboard y se pasan a la IA como
# contexto, para que nadie interprete un hueco de datos como caída de ventas.
NOTAS = [
    "Noviembre 2026 está en curso: por ahora solo ha reportado Wako. El dashboard muestra por defecto "
    "hasta octubre (último mes cerrado); si eliges noviembre en el filtro de meses, ese mes estará incompleto.",
    "Brinks (Venezuela) es cliente nuevo y comenzará a reportar desde noviembre 2026.",
    "DIEK (Honduras) no envió octubre 2026: ese mes es un ESTIMADO con su promedio mensual de enero a "
    "septiembre 2026 ($8.490), por indicación de la gerencia.",
    "Febeca (Binter, Venezuela) es cliente nuevo desde octubre 2026: no tiene historial de 2025, "
    "así que su venta suma al crecimiento frente al año anterior.",
]

# ---------------------------------------------------------------------------

MESES = ["ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO",
         "SEPTIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE"]
SIN_DESGLOSE = "Sin desglose por línea"


def cargar(ruta):
    df = pd.read_excel(ruta, sheet_name="BASE_LIMPIA")
    df = df[df["INCLUIR_EN_TOTAL_VENTA"] == True].copy()
    # Normalizar texto: "MAYO " con espacio (2021-2023) dejaba esos meses en $0.
    df["MES"] = df["MES"].astype(str).str.strip().str.upper()
    df["NOMBRE"] = df["NOMBRE"].astype(str).str.replace("\xa0", " ", regex=False).str.strip()
    df["PAIS"] = df["PAIS"].astype(str).str.strip().str.upper()
    df["USD"] = pd.to_numeric(df["SELL OUT"], errors="coerce").fillna(0)
    df["UND"] = pd.to_numeric(df["UNIDADES"], errors="coerce").fillna(0)
    df = df[df["MES"].isin(MESES)]
    df["M"] = df["MES"].map(MESES.index)
    df["AÑO"] = df["AÑO"].astype(int)
    df["CLIENTE"] = df["NOMBRE"].map(lambda n: NOMBRES_MAP.get(n, n.title()))
    # Línea: solo las filas que sí son línea de producto; el resto (TOTAL,
    # PROMEDIO, SIN LINEA) es venta real sin desglose.
    es_linea = df["ES_LINEA_PRODUCTO"].astype(str).str.upper().eq("TRUE")
    df["LIN"] = df["LINEA"].where(es_linea, SIN_DESGLOSE)
    # Filas PROMEDIO = mes estimado con el promedio del cliente (no reportado).
    df["EST"] = df["LINEA"].astype(str).str.upper().str.startswith("PROMEDIO")
    return df


def main():
    ruta = sys.argv[1] if len(sys.argv) > 1 else input("Ruta al archivo Excel limpio: ").strip()
    ruta = Path(ruta)
    if not ruta.exists():
        print(f"Archivo no encontrado: {ruta}")
        sys.exit(1)
    df = cargar(ruta)

    anios = sorted(df["AÑO"].unique())
    ultimo_anio = int(max(anios))
    meses_ult = sorted(df[(df["AÑO"] == ultimo_anio) & (df["USD"] > 0)]["M"].unique())
    ultimo_m = int(meses_ult[-1]) if meses_ult else 0

    # --- Registros detallados ---
    g = (df.groupby(["AÑO", "M", "PAIS", "CLIENTE", "LIN"], as_index=False)[["USD", "UND"]].sum())
    g = g[(g["USD"] != 0) | (g["UND"] != 0)]
    registros = [[int(r.AÑO), int(r.M), r.PAIS, r.CLIENTE, r.LIN, round(float(r.USD), 2), round(float(r.UND), 2)]
                 for r in g.itertuples(index=False)]

    # --- Ficha de clientes ---
    pais_cli = df.groupby("CLIENTE")["PAIS"].agg(lambda s: s.value_counts().idxmax()).to_dict()
    for c, (p, _, _) in CLIENTES_SIN_DATOS.items():
        pais_cli.setdefault(c, p)
    clientes = {c: {"pais": p, "asesora": ASESORAS.get(c, ""), "oculto": c in CLIENTES_OCULTOS}
                for c, p in sorted(pais_cli.items())}

    # --- Cumplimiento de reporte (año en curso) ---
    # Estado por cliente y mes: "ok" reportó, "pendiente" debía reportar y no
    # hay datos, "na" todavía no era cliente.
    rep_ult = df[(df["AÑO"] == ultimo_anio) & ~df["EST"]].groupby("CLIENTE")["M"].apply(set).to_dict()
    est_ult = df[(df["AÑO"] == ultimo_anio) & df["EST"]].groupby("CLIENTE")["M"].apply(set).to_dict()
    primer_mes = df.groupby("CLIENTE").apply(lambda x: (x["AÑO"] * 12 + x["M"]).min()).to_dict()
    for c, (_, a, m) in CLIENTES_SIN_DATOS.items():
        primer_mes.setdefault(c, a * 12 + (m - 1))
    reporte = {}
    for c, info in clientes.items():
        if info["oculto"]:
            continue
        fila = []
        for m in range(ultimo_m + 1):
            if ultimo_anio * 12 + m < primer_mes.get(c, 0):
                fila.append("na")
            else:
                fila.append("ok" if m in rep_ult.get(c, set())
                            else "estimado" if m in est_ult.get(c, set()) else "pendiente")
        reporte[c] = fila

    # Último mes CERRADO: todos los clientes que debían reportar ya reportaron
    # (o se estimaron). El dashboard abre por defecto hasta ese mes, para no
    # mostrar un mes en curso como si fuera una caída.
    ultimo_cerrado = ultimo_m
    for m in range(ultimo_m, -1, -1):
        estados = [f[m] for f in reporte.values() if f[m] != "na"]
        if all(e in ("ok", "estimado") for e in estados):
            ultimo_cerrado = m
            break

    # --- Meses estimados (cliente-mes con fila PROMEDIO) ---
    e = df[df["EST"]].groupby(["AÑO", "M", "CLIENTE"], as_index=False)["USD"].sum()
    estimados = [[int(r.AÑO), int(r.M), r.CLIENTE, round(float(r.USD), 2)] for r in e.itertuples(index=False)]

    # --- Resúmenes anteriores (compatibilidad) ---
    mensual = {int(a): [round(df[(df["AÑO"] == a) & (df["M"] == m)]["USD"].sum(), 2) for m in range(12)] for a in anios}
    paises = sorted(df["PAIS"].unique())
    pais_d = {p: {int(a): round(df[(df["PAIS"] == p) & (df["AÑO"] == a)]["USD"].sum(), 2) for a in anios} for p in paises}
    mensual_pais_d = {p: {int(a): [round(df[(df["PAIS"] == p) & (df["AÑO"] == a) & (df["M"] == m)]["USD"].sum(), 2)
                                   for m in range(12)] for a in anios} for p in paises}
    visibles = [c for c in clientes if not clientes[c]["oculto"] and c in df["CLIENTE"].unique()]
    cli_d = {c: {int(a): round(df[(df["CLIENTE"] == c) & (df["AÑO"] == a)]["USD"].sum(), 2) for a in anios} for c in visibles}
    mensual_cli_d = {c: {int(a): [round(df[(df["CLIENTE"] == c) & (df["AÑO"] == a) & (df["M"] == m)]["USD"].sum(), 2)
                                  for m in range(12)] for a in anios} for c in visibles}

    data = {
        "ultima_actualizacion": str(date.today()),
        "ultimo_mes": MESES[ultimo_m],
        "ultimo_anio": ultimo_anio,
        "ultimo_mes_cerrado": MESES[ultimo_cerrado],
        "campos_registros": ["anio", "mes", "pais", "cliente", "linea", "usd", "unidades"],
        "registros": registros,
        "clientes_info": clientes,
        "reporte": reporte,
        "estimados": estimados,
        "sin_desglose": SIN_DESGLOSE,
        "notas": NOTAS,
        "mensual": mensual,
        "paises": pais_d,
        "clientes": cli_d,
        "mensual_paises": mensual_pais_d,
        "mensual_clientes": mensual_cli_d,
    }

    out = Path("data/sellout.json")
    out.parent.mkdir(exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))

    print(f"✅ data/sellout.json actualizado — {len(registros)} registros, {len(paises)} países, "
          f"{len(visibles)} clientes visibles, hasta {MESES[ultimo_m]} {ultimo_anio}")
    pend = {c: [MESES[i][:3] for i, x in enumerate(f) if x == "pendiente"] for c, f in reporte.items()}
    pend = {c: v for c, v in pend.items() if v}
    if pend:
        print("⚠️  Pendientes de reporte en", ultimo_anio, ":", pend)
    print("Siguiente paso: subir data/sellout.json a GitHub (Vercel publica solo).")


if __name__ == "__main__":
    main()
