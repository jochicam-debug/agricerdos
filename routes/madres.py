"""
Rutas HTTP de madres: listado, ficha, DNP, maternidad, edición, debug DNP, prueba WhatsApp.

Registradas con register_madres_routes(app) para conservar url_for y endpoints.

Persistencia: PostgreSQL vía ``db_conn`` y ``repositories.madres_repository`` para lecturas
repetidas. La prueba WhatsApp (Selenium) vive en ``integrations.whatsapp_desktop_selenium``
y depende de variables de entorno; no es parte del core del servidor web.
"""
from __future__ import annotations

import logging
import os

from db.connection import db_conn
from integrations.whatsapp_desktop_selenium import enviar_alerta_whatsapp_desktop
from repositories import madres_repository as _madres_repo
from utils.diagnostics import abort_diagnostics_if_disabled

logger = logging.getLogger("agricerdos")


def probar_alerta_madre():
    """Ruta de prueba WhatsApp; deshabilitada en producción salvo ENABLE_DIAGNOSTIC_ROUTES=1."""
    abort_diagnostics_if_disabled()
    madre = "M1234"  # podés cambiarlo por cualquier madre real
    estado = "Repitió celo"
    mensaje = f"🔔 Atención: La madre {madre} necesita revisión. Motivo: {estado}."

    numero = (os.environ.get("AGRICERDOS_WHATSAPP_TEST_NUMBER") or "5492604647987").strip()
    try:
        ok = enviar_alerta_whatsapp_desktop(numero, mensaje)
        if ok:
            return f"✅ Mensaje enviado para la madre {madre}."
        return (
            "❌ No se pudo usar Selenium/WhatsApp. Definí AGRICERDOS_CHROMEDRIVER_PATH y "
            "AGRICERDOS_SELENIUM_USER_DATA_DIR (ver integrations/whatsapp_desktop_selenium.py)."
        )
    except Exception as e:
        return f"❌ Error al enviar alerta: {e}"

# ======================= DEBUG DNP (verificar cálculo) =======================
def debug_dnp(madre_num):
    """Devuelve JSON con DNP calculado para una madre. Útil para verificar si el cálculo es correcto."""
    abort_diagnostics_if_disabled()
    import pandas as pd
    import unicodedata, re
    from utils.repro import calcular_dnp_y_matching

    def norm_header(x):
        x = str(x or '').strip().lower()
        x = ''.join(c for c in unicodedata.normalize('NFKD', x) if not unicodedata.combining(c))
        return x.replace(' ', '').replace('\u00a0', '')  # igual que madre_ficha (sin replace _)
    def extraer_numero_madre(valor):
        m = re.search(r'(\d+)', str(valor).strip())
        return int(m.group(1)) if m else None

    try:
        with db_conn() as conn:
            df_ins = _madres_repo.fetch_inseminacion_dataframe_fallback(conn)
            df_nac = _madres_repo.fetch_nacimientos_dataframe(conn)
    except Exception as e:
        return {"error": str(e)}, 500

    df_ins.columns = [norm_header(c) for c in df_ins.columns]
    df_nac.columns = [norm_header(c) for c in df_nac.columns]
    df_ins['madre_num'] = pd.to_numeric(df_ins['madre'].apply(extraer_numero_madre), errors='coerce')
    df_nac['madre_num'] = pd.to_numeric(df_nac['madre'].apply(extraer_numero_madre), errors='coerce')
    df_ins = df_ins[df_ins['madre_num'] == madre_num].copy()
    df_nac = df_nac[df_nac['madre_num'] == madre_num].copy()
    df_ins['fecha'] = pd.to_datetime(df_ins['fecha'], errors='coerce', dayfirst=True)
    df_nac['fecha'] = pd.to_datetime(df_nac['fecha'], errors='coerce', dayfirst=True)

    df = calcular_dnp_y_matching(df_ins, df_nac)
    rows = []
    for _, r in df.iterrows():
        rows.append({
            "fecha_ia": str(r["fecha"].date()) if pd.notna(r.get("fecha")) else None,
            "parto_asociado": str(r["fecha_parto_anterior"].date()) if pd.notna(r.get("fecha_parto_anterior")) else None,
            "fecha_destete": str(r["fecha_destete"].date()) if pd.notna(r.get("fecha_destete")) else None,
            "fecha_siguiente_ia": str(r["fecha_siguiente_ia"].date()) if pd.notna(r.get("fecha_siguiente_ia")) else None,
            "dnp_ia": int(r["dnp_ia"]) if pd.notna(r.get("dnp_ia")) else None,
            "dnp_para_lista": int(r["dnp_para_lista"]) if pd.notna(r.get("dnp_para_lista")) else None,
            "dnp_inconsistencia": bool(r.get("dnp_inconsistencia")),
        })
    return {"madre_num": madre_num, "inseminaciones": rows}
# ======================= DNP MENSUAL (solo madres activas) =======================
# DNP = días entre destete (parto+21) y la siguiente inseminación.
# Reparte los días estrictamente por mes: si 20 días caen 7 en oct y 13 en nov, oct=7, nov=13.
def madres_dnp():
    import pandas as pd
    from flask import render_template, request
    from datetime import timedelta
    import unicodedata
    import re

    def norm_header(x):
        x = str(x or '').strip().lower()
        x = ''.join(c for c in unicodedata.normalize('NFKD', x) if not unicodedata.combining(c))
        return x.replace(' ', '').replace('\u00a0', '')

    def extraer_numero_madre(valor):
        m = re.search(r'(\d+)', str(valor).strip())
        return int(m.group(1)) if m else None

    def es_activa(row, df):
        for col in ['estado', 'situacion', 'status']:
            if col in df.columns:
                v = str(row.get(col, '')).strip().lower()
                if v == 'activa':
                    return True
        return False

    valores_por_mes = {}  # (anio, mes) -> (valor_pesos, valor_dolares)
    if request.method == 'POST':
        for k, v in request.form.items():
            if k.startswith('valor_pesos_'):
                key = k.replace('valor_pesos_', '')
                try:
                    anio, mes = map(int, key.split('_'))
                    vd = float(request.form.get(f'valor_dolares_{key}') or 0)
                except (ValueError, TypeError):
                    continue
                try:
                    vp = float(v or 0)
                except (ValueError, TypeError):
                    vp = 0.0
                valores_por_mes[(anio, mes)] = (vp, vd)
        for k, v in request.form.items():
            if k.startswith('valor_dolares_'):
                key = k.replace('valor_dolares_', '')
                try:
                    anio, mes = map(int, key.split('_'))
                except (ValueError, TypeError):
                    continue
                if (anio, mes) not in valores_por_mes:
                    try:
                        vd = float(v or 0)
                    except (ValueError, TypeError):
                        vd = 0.0
                    valores_por_mes[(anio, mes)] = (0.0, vd)
    else:
        for k, v in request.args.items():
            if k.startswith('vp_'):
                key = k.replace('vp_', '')
                try:
                    anio, mes = map(int, key.split('_'))
                    vd = float(request.args.get(f'vd_{key}') or 0)
                except (ValueError, TypeError):
                    continue
                try:
                    vp = float(v or 0)
                except (ValueError, TypeError):
                    vp = 0.0
                valores_por_mes[(anio, mes)] = (vp, vd)

    try:
        with db_conn() as conn:
            df_madres = _madres_repo.fetch_madres_dataframe(conn)
            df_nac = _madres_repo.fetch_nacimientos_dataframe(conn)
            df_ins = _madres_repo.fetch_inseminacion_dataframe_fallback(conn)
    except Exception as e:
        return f"❌ Error al leer datos: {e}", 500

    # Madres activas (buscar en estado, situacion o status)
    df_madres.columns = [norm_header(c) for c in df_madres.columns]
    if 'madre' not in df_madres.columns:
        return "❌ La tabla 'madres' debe tener columna 'madre'.", 400
    madres_activas_set = set()
    for _, row in df_madres.iterrows():
        if es_activa(row, df_madres):
            n = extraer_numero_madre(row.get('madre'))
            if n is not None:
                madres_activas_set.add(n)

    from utils.repro import calcular_dnp_y_matching
    df_nac.columns = [norm_header(c) for c in df_nac.columns]
    df_ins.columns = [norm_header(c) for c in df_ins.columns]
    df_nac['madre_num'] = df_nac['madre'].apply(extraer_numero_madre)
    df_ins['madre_num'] = df_ins['madre'].apply(extraer_numero_madre)
    df_nac['fecha'] = pd.to_datetime(df_nac['fecha'], errors='coerce', dayfirst=True)
    df_ins['fecha'] = pd.to_datetime(df_ins['fecha'], errors='coerce', dayfirst=True)

    df_calc = calcular_dnp_y_matching(df_ins, df_nac)

    # Por cada IA con DNP, repartir días por mes (solo madres activas)
    from collections import defaultdict
    dias_por_mes = defaultdict(int)

    for _, r in df_calc.iterrows():
        madre_num = r.get('madre_num')
        if madre_num is None or pd.isna(madre_num):
            continue
        try:
            mn = int(float(madre_num))
        except (ValueError, TypeError):
            continue
        if mn not in madres_activas_set:
            continue
        dnp = r.get('dnp_ia')
        if pd.isna(dnp) or dnp is None:
            continue
        try:
            if int(float(dnp)) < 0:
                continue
        except (ValueError, TypeError):
            continue
        fd = r.get('fecha_destete')
        fi = r.get('fecha')
        if pd.isna(fd) or pd.isna(fi):
            continue
        try:
            fd = fd.date() if hasattr(fd, 'date') else fd
            fi = fi.date() if hasattr(fi, 'date') else fi
        except Exception:
            continue
        d = fd
        while d < fi:
            key = (d.year, d.month)
            dias_por_mes[key] += 1
            d += timedelta(days=1)

    # Ordenar por año-mes y formatear para plantilla
    meses_orden = sorted(dias_por_mes.keys(), key=lambda x: (x[0], x[1]))
    NOMES = ['', 'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    filas = []
    total_acum = 0
    total_pesos = 0.0
    total_dolares = 0.0
    for (anio, mes) in meses_orden:
        dias = dias_por_mes[(anio, mes)]
        total_acum += dias
        vp, vd = valores_por_mes.get((anio, mes), (0.0, 0.0))
        costo_pesos = round(dias * vp, 2)
        costo_dolares = round(dias * vd, 2)
        total_pesos += costo_pesos
        total_dolares += costo_dolares
        filas.append({
            'anio': anio,
            'mes': mes,
            'mes_nombre': NOMES[mes],
            'periodo': f"{NOMES[mes]} {anio}",
            'periodo_key': f"{anio}_{mes}",
            'dias': dias,
            'total_acumulado': total_acum,
            'valor_pesos': vp,
            'valor_dolares': vd,
            'costo_pesos': costo_pesos,
            'costo_dolares': costo_dolares
        })

    return render_template(
        'madres_dnp.html',
        filas=filas,
        total_madres_activas=len(madres_activas_set),
        total_pesos=round(total_pesos, 2),
        total_dolares=round(total_dolares, 2),
        total_dias=sum(dias_por_mes.values())
    )


# ======================= FICHA MADRE (SQL) =======================

def madre_ficha(nombre):
    import pandas as pd
    from flask import render_template, request
    from urllib.parse import unquote
    from datetime import timedelta, date
    import unicodedata, re
    from utils.repro import (
        _es_si_campo,
        calcular_dnp_y_matching,
        _fecha_parto_efectiva,
        motivo_dnp_vacio,
        parse_fecha_columna_ia,
    )

    def formato_fecha(f):
        try:
            return f.strftime('%d/%m/%Y') if pd.notnull(f) else '—'
        except Exception:
            return '—'

    def normalizar(t):
        if not isinstance(t, str):
            return ''
        t = t.strip().lower()
        return ''.join(c for c in unicodedata.normalize('NFKD', t) if not unicodedata.combining(c))

    def extraer_numero_madre(valor):
        """Extrae el primer número (ej: 'Madre 123' -> 123) para cruzar inseminacion con nacimientos."""
        valor = str(valor).strip()
        m = re.search(r'(\d+)', valor)
        return int(m.group(1)) if m else None

    def norm_header(x: str) -> str:
        x = str(x or '').strip().lower()
        x = ''.join(c for c in unicodedata.normalize('NFKD', x) if not unicodedata.combining(c))
        return x.replace(' ', '').replace('\u00a0', '')

    def to_int_safe(v):
        try:
            v = pd.to_numeric(v)
            if pd.isna(v):
                return 0
            return int(v)
        except Exception:
            return 0

    # ---------- lectura desde BD (cruzar inseminacion con nacimientos) ----------
    # Misma tabla que ver_inseminacion (utils.repro_normalization.get_inseminacion_table_name):
    # si existen inseminaciones e inseminacion, usar plural; evita DNP distinto entre pantallas.
    try:
        with db_conn() as conn:
            df_madres = _madres_repo.fetch_madres_dataframe(conn)
            df_nac = _madres_repo.fetch_nacimientos_dataframe(conn)
            df_ins, _tab_ins_ficha, pk_ins_raw = _madres_repo.fetch_inseminacion_for_ficha(conn)
            if not _tab_ins_ficha:
                return "❌ No se encontró tabla de inseminaciones (inseminaciones / inseminacion).", 500
    except Exception as e:
        return f"❌ Error al leer datos desde la base: {e}", 500

    nombre_raw = unquote(nombre)
    nombre_norm = normalizar(nombre_raw)
    madre_num = extraer_numero_madre(nombre_norm)

    # --- Info madre ---
    df_madres.columns = [norm_header(c) for c in df_madres.columns]
    if 'madre' in df_madres.columns:
        df_madres['madre_norm'] = df_madres['madre'].astype(str).map(normalizar)
        df_madres['madre_num'] = df_madres['madre_norm'].map(extraer_numero_madre)
        info_row = df_madres[df_madres['madre_num'] == madre_num].head(1)
    else:
        info_row = pd.DataFrame()

    datos_madre = {}
    if not info_row.empty:
        def take(col_aliases, default='—'):
            for c in col_aliases:
                if c in info_row.columns:
                    val = info_row.iloc[0][c]
                    if 'fecha' in c:
                        try:
                            val = formato_fecha(pd.to_datetime(val, errors='coerce', dayfirst=True))
                        except Exception:
                            val = '—'
                    return '—' if (pd.isna(val) or val == '') else val
            return default

        datos_madre = {
            'fecha_ingreso': take(['fecha_ingreso', 'fechaingreso', 'ingreso', 'alta']),
            'genetica': take(['genetica', 'genética']),
            'estado': take(['estado', 'situacion', 'status'], default='Activa')
        }
    else:
        datos_madre = {'fecha_ingreso': '—', 'genetica': '—', 'estado': 'Activa'}

    # --- Nacimientos de la madre ---
    df_nac.columns = [norm_header(c) for c in df_nac.columns]
    if 'madre' not in df_nac.columns:
        return "❌ La tabla 'nacimientos' debe tener columna 'madre'.", 400
    # Fallback: si la columna fecha tiene otro nombre (fecha_nacimiento, fechanac, etc)
    col_fecha_nac = 'fecha' if 'fecha' in df_nac.columns else None
    if not col_fecha_nac:
        for cand in ['fecha_nacimiento', 'fechanacimiento', 'fechanac', 'fechaparto']:
            if cand in df_nac.columns:
                col_fecha_nac = cand
                df_nac = df_nac.rename(columns={cand: 'fecha'})
                break
    if not col_fecha_nac:
        return "❌ La tabla 'nacimientos' debe tener columna de fecha ('fecha', 'fecha_nacimiento', etc).", 400

    df_nac['madre_norm'] = df_nac['madre'].astype(str).map(normalizar)
    df_nac['madre_num'] = df_nac['madre_norm'].map(extraer_numero_madre)
    nac_m = df_nac[df_nac['madre_num'] == madre_num].copy()
    nac_m['fecha'] = pd.to_datetime(nac_m['fecha'], errors='coerce', dayfirst=True)

    # fecha destete si existe; si no, estimamos +21
    col_fdest = None
    for c in ['fechadestete', 'fecha_destete', 'fechadest', 'destete']:
        if c in nac_m.columns:
            col_fdest = c
            nac_m[c] = pd.to_datetime(nac_m[c], errors='coerce', dayfirst=True)
            break

    # --- Inseminaciones de la madre ---
    df_ins.columns = [norm_header(c) for c in df_ins.columns]
    pk_ins_norm = norm_header(pk_ins_raw) if pk_ins_raw else None
    if pk_ins_norm and pk_ins_norm in df_ins.columns and pk_ins_norm != "id":
        df_ins["id"] = df_ins[pk_ins_norm]
    elif "id" not in df_ins.columns:
        df_ins.insert(0, "id", df_ins.index.astype(int))

    if 'madre' not in df_ins.columns or 'fecha' not in df_ins.columns:
        return "❌ La tabla 'inseminacion' debe tener columnas 'madre' y 'fecha'.", 400

    df_ins['madre_norm'] = df_ins['madre'].astype(str).map(normalizar)
    df_ins['madre_num'] = df_ins['madre_norm'].map(extraer_numero_madre)
    ia_m = df_ins[df_ins['madre_num'] == madre_num].copy()
    ia_m['fecha'] = ia_m['fecha'].apply(parse_fecha_columna_ia)

    # ------------- DNP por IA (helper central) -------------
    ia_m = calcular_dnp_y_matching(ia_m, nac_m)
    ia_m['dnp_motivo'] = ia_m.apply(motivo_dnp_vacio, axis=1)

    for col in ['repitio', 'aborto', 'fechaparto', 'observaciones', 'padrillo']:
        if col not in ia_m.columns:
            ia_m[col] = ''

    # Fecha de parto final
    ia_m['fechaparto_est'] = pd.NaT
    mask_sin_outcome = (
        ia_m['fecha'].notna()
        & ~ia_m['repitio'].apply(_es_si_campo)
        & ~ia_m['aborto'].apply(_es_si_campo)
        & ia_m['match_parto'].isna()
    )
    ia_m.loc[mask_sin_outcome, 'fechaparto_est'] = ia_m.loc[mask_sin_outcome, 'fecha'] + pd.to_timedelta(114, unit='D')
    ia_m['fechaparto_final'] = ia_m['match_parto'].combine_first(
        ia_m['fechaparto_est']
    ).combine_first(ia_m.get('fechaparto', pd.NaT))

    # --------- DNP: exceso post destete hasta la siguiente IA (máx. 0, días − 6 de retorno a celo) ----------
    def dnp_valor_final(r):
        """DNP desde calcular_dnp_y_matching (dnp_para_lista en la IA siguiente al intervalo cerrado)."""
        rep = _es_si_campo(r.get("repitio"))
        abo = _es_si_campo(r.get("aborto"))
        if rep or abo:
            return 0
        for k in ('dnp_para_lista', 'dnp_ia'):
            if k not in r.index:
                continue
            val = r.get(k)
            if pd.isna(val) or val is None:
                continue
            try:
                n = int(val)
                if n < 0 or n > 1200:
                    return None
                return n
            except (ValueError, TypeError):
                return None
        return None

    # Tabla de nacimientos (necesaria para col y chart_ciclos)
    def col(df, *cands):
        for c in cands:
            if c in df.columns:
                return c
        return None

    c_vivos   = col(nac_m, 'nacidosvivos', 'nacidos_vivos', 'vivos')
    c_muertos = col(nac_m, 'nacidosmuertos', 'nacidos_muertos', 'muertos')
    c_mat     = col(nac_m, 'muertosenmaternidad', 'muertos_en_maternidad', 'maternidad')
    c_mom     = col(nac_m, 'momias')
    c_apl     = col(nac_m, 'aplastados')
    c_dest    = col(nac_m, 'destetados')
    c_ced     = col(nac_m, 'ced')
    c_rec     = col(nac_m, 'rec')
    c_pcam    = col(nac_m, 'pesocamada(kg)', 'pesocamada', 'pesocamadakg')
    c_pprom   = col(nac_m, 'pesopromedio(kg)', 'pesopromedio')

    # Mapa fecha_parto_efectiva -> (nacidos, destetados) desde tabla nacimientos
    # Usar misma lógica que repro: fecha_destete-21 o fecha, para que coincida con match_parto
    mapa_nacimiento = {}
    col_nacidos = next((c for c in nac_m.columns if 'nacido' in c.lower() and 'vivo' in c.lower()), None)
    col_dest = next((c for c in nac_m.columns if c.lower() == 'destetados'), None) or next((c for c in nac_m.columns if 'destetados' in c.lower() and 'fecha' not in c.lower()), None)
    for _, nr in nac_m.iterrows():
        fd = _fecha_parto_efectiva(nr, col_fecha_nac, col_fdest)
        if fd is not None:
            nv = to_int_safe(nr.get(col_nacidos)) if col_nacidos else 0
            dt = to_int_safe(nr.get(col_dest)) if col_dest else 0
            mapa_nacimiento[fd] = (nv, dt)

    # Inseminaciones para ficha y datos del gráfico
    inseminaciones = []
    chart_ciclos = []
    ia_m = ia_m.sort_values('fecha', na_position='last')

    def _id_fila_ia_edit(r, idx_fallback):
        """ID de BD para url editar_inseminacion (no el índice de pandas)."""
        v = r.get("id")
        if v is not None and not (isinstance(v, float) and pd.isna(v)):
            try:
                return str(int(float(v)))
            except (TypeError, ValueError):
                pass
        return str(idx_fallback)

    for i, r in ia_m.iterrows():
        fec_ia = formato_fecha(r.get('fecha'))
        fecha_futura = False
        if pd.notna(r.get('fecha')):
            try:
                fecha_futura = pd.Timestamp(r['fecha']).date() > date.today()
            except Exception:
                fecha_futura = False
        fp_real = r.get('match_parto')
        fec_pa = formato_fecha(r.get('fechaparto_final'))
        dnp_val = dnp_valor_final(r)
        _dm = r.get('dnp_motivo')
        inseminaciones.append({
            'id': _id_fila_ia_edit(r, i),
            'fecha': fec_ia,
            'fecha_futura': fecha_futura,
            'fecha_parto': fec_pa,
            'padrillo': '' if pd.isna(r.get('padrillo')) else str(r['padrillo']).replace('nan', ''),
            'llego_a_parto': 'Sí' if pd.notna(fp_real) else 'No',
            'repitio': r.get('repitio', ''),
            'aborto': r.get('aborto', ''),
            'observaciones': '' if pd.isna(r.get('observaciones')) else str(r['observaciones']).replace('nan', ''),
            'dnp': dnp_val,
            'dnp_ia': dnp_val,
            'dnp_motivo': '' if pd.isna(_dm) else str(_dm),
        })
        nacidos = 0
        destetados = 0
        if fp_real is not None and not pd.isna(fp_real):
            fp_d = fp_real.date() if hasattr(fp_real, 'date') else fp_real
            for fn_d, (nv, dt) in mapa_nacimiento.items():
                if (fn_d == fp_d) or (abs((fn_d - fp_d).days) <= 2):
                    nacidos = nv
                    destetados = dt
                    break
        dnp_str = str(dnp_val) if dnp_val is not None and dnp_val != '' and str(dnp_val) != '–' else '—'
        chart_ciclos.append({
            'fecha_ia': fec_ia,
            'fecha_parto': fec_pa,
            'dnp': dnp_str,
            'nacidos': nacidos,
            'destetados': destetados,
        })

    eventos = []
    t_vivos = t_muertos = t_mat = t_mom = t_apl = t_dest = t_ced = t_rec = 0

    nac_m_sorted = nac_m.sort_values('fecha', na_position='last')
    for i, r in nac_m_sorted.iterrows():
        f_str = formato_fecha(r.get('fecha'))
        if col_fdest:
            fd_str = formato_fecha(r.get(col_fdest))
        else:
            try:
                est = r['fecha'] + timedelta(days=21) if pd.notnull(r['fecha']) else None
            except Exception:
                est = None
            fd_str = formato_fecha(est)

        vivos   = to_int_safe(r.get(c_vivos))   if c_vivos   else 0
        muertos = to_int_safe(r.get(c_muertos)) if c_muertos else 0
        mat     = to_int_safe(r.get(c_mat))     if c_mat     else 0
        momias  = to_int_safe(r.get(c_mom))     if c_mom     else 0
        apl     = to_int_safe(r.get(c_apl))     if c_apl     else 0
        dest    = to_int_safe(r.get(c_dest))    if c_dest    else 0
        ced     = to_int_safe(r.get(c_ced))     if c_ced     else 0
        rec     = to_int_safe(r.get(c_rec))     if c_rec     else 0
        pcam    = r.get(c_pcam)  if (c_pcam  and c_pcam  in nac_m.columns) else None
        pprom   = r.get(c_pprom) if (c_pprom and c_pprom in nac_m.columns) else None

        eventos.append({
            'id': str(i),
            'fecha_str': f_str,
            'fecha_destete_str': fd_str,
            'nacidos_vivos': vivos,
            'nacidos_muertos': muertos,
            'muertos_maternidad': mat,
            'momias': momias,
            'aplastados': apl,
            'destetados': dest,
            'ced': ced,
            'rec': rec,
            'peso_camada': float(pcam) if pd.notna(pcam) else None,
            'peso_promedio': float(pprom) if pd.notna(pprom) else None,
            'dias_caidos': '—',
        })

        t_vivos += vivos
        t_muertos += muertos
        t_mat += mat
        t_mom += momias
        t_apl += apl
        t_dest += dest
        t_ced += ced
        t_rec += rec

    totales = {
        'nacidos_vivos': t_vivos,
        'nacidos_muertos': t_muertos,
        'muertos_maternidad': t_mat,
        'momias': t_mom,
        'aplastados': t_apl,
        'destetados': t_dest,
        'ced': t_ced,
        'rec': t_rec,
    }

    n_ev = max(1, len(eventos))
    promedios = {
        'vivos': round(t_vivos / n_ev, 1),
        'muertos': round(t_muertos / n_ev, 1),
        'maternidad': round(t_mat / n_ev, 1),
        'momias': round(t_mom / n_ev, 1),
        'aplastados': round(t_apl / n_ev, 1),
        'destetados': round(t_dest / n_ev, 1),
        'ced': round(t_ced / n_ev, 1),
        'rec': round(t_rec / n_ev, 1),
    }
    tasa_destete_prom = round((t_dest / t_vivos * 100), 1) if t_vivos > 0 else 0.0
    tasa_destete = tasa_destete_prom

    # Resumen por año calendario: nacidos vivos, destetados, eventos e inseminaciones por año
    resumen_por_anio = {}
    for _, nr in nac_m.iterrows():
        fd = _fecha_parto_efectiva(nr, col_fecha_nac, col_fdest)
        if fd is not None:
            anio = fd.year
            nv = to_int_safe(nr.get(col_nacidos)) if col_nacidos else 0
            dt = to_int_safe(nr.get(col_dest)) if col_dest else 0
            if anio not in resumen_por_anio:
                resumen_por_anio[anio] = {'nacidos_vivos': 0, 'destetados': 0, 'eventos': 0, 'inseminaciones': 0}
            resumen_por_anio[anio]['nacidos_vivos'] += nv
            resumen_por_anio[anio]['destetados'] += dt
            resumen_por_anio[anio]['eventos'] += 1
    for _, r in ia_m.iterrows():
        fi = r.get('fecha')
        if pd.notna(fi):
            anio = fi.year if hasattr(fi, 'year') else fi
            if anio not in resumen_por_anio:
                resumen_por_anio[anio] = {'nacidos_vivos': 0, 'destetados': 0, 'eventos': 0, 'inseminaciones': 0}
            resumen_por_anio[anio]['inseminaciones'] += 1
    resumen_por_anio = [{'anio': a, 'nacidos_vivos': v['nacidos_vivos'], 'destetados': v['destetados'],
                         'eventos': v['eventos'], 'inseminaciones': v['inseminaciones']}
                        for a, v in sorted(resumen_por_anio.items())]

    dnp_total_historico = 0
    for _, r in ia_m.iterrows():
        v = r.get('dnp_ia')
        if pd.notna(v):
            try:
                dnp_total_historico += int(v)
            except (TypeError, ValueError):
                pass

    return render_template(
        'ficha_madre.html',
        madre=nombre_raw,
        info_madre=datos_madre,
        eventos=eventos,
        inseminaciones=inseminaciones,
        totales=totales,
        promedios=promedios,
        tasa_destete=tasa_destete,
        tasa_destete_prom=tasa_destete_prom,
        chart_ciclos=chart_ciclos,
        resumen_por_anio=resumen_por_anio,
        dnp_total_historico=dnp_total_historico,
        pdf=request.args.get('pdf') == '1',
    )
# ======================= LISTA MADRES (SQL) =======================
def lista_madres():
    import pandas as pd
    from flask import render_template, request

    try:
        with db_conn() as conn:
            df = _madres_repo.fetch_madres_dataframe(conn)
    except Exception as e:
        return f"❌ Error al leer la tabla 'madres': {e}", 500

    if df.empty:
        return render_template(
            "madres_listado.html",
            madres_info={},
            madres_alerta=[],
            total_activas=0,
            total_retiradas=0,
            total_general=0,
            mostrar_todas=False
        )

    df.columns = df.columns.str.strip().str.lower()

    if 'madre' not in df.columns:
        return "❌ No se encontró la columna 'madre' en la tabla Madres.", 500

    df['madre'] = df['madre'].astype(str).str.strip()

    # Filtro: sólo activas por defecto
    mostrar_todas = request.args.get('mostrar_todas') == '1'
    if not mostrar_todas and 'estado' in df.columns:
        df = df[df['estado'].astype(str).str.strip().str.lower() == 'activa']

    # columna días caídos
    if 'dias_caidos' in df.columns:
        df['dias_caidos'] = pd.to_numeric(df['dias_caidos'], errors='coerce').fillna(0)
    else:
        df['dias_caidos'] = 0

    # fecha de ingreso
    def formato_fecha(f):
        if pd.notnull(f):
            try:
                f = pd.to_datetime(f, errors='coerce')
                return f.strftime('%Y-%m-%d') if pd.notnull(f) else ''
            except Exception:
                return ''
        return ''

    # nombre de columna de fecha de ingreso (variante robusta)
    col_fecha_ing = None
    for c in df.columns:
        if 'fecha' in c and 'ingreso' in c:
            col_fecha_ing = c
            break

    madres_info = {}
    for _, row in df.iterrows():
        madre = row['madre']
        fecha_raw = row.get(col_fecha_ing, pd.NaT) if col_fecha_ing else pd.NaT
        fecha_ingreso = formato_fecha(fecha_raw)

        madres_info[madre] = {
            'fecha': fecha_ingreso,
            'genetica': row.get('genetica', ''),
            'estado': row.get('estado', ''),
            'dias_caidos': row.get('dias_caidos', 0),
            'dnp_total': 0,
        }

    # Suma histórica de DNP por número de madre (misma lógica que ficha / inseminaciones)
    try:
        import re as _re
        import unicodedata as _ud

        def _nh_lista_madres(x):
            x = str(x or "").strip().lower()
            x = "".join(c for c in _ud.normalize("NFKD", x) if not _ud.combining(c))
            return x.replace(" ", "").replace("\u00a0", "").replace("_", "")

        from utils.repro import calcular_dnp_y_matching as _calc_dnp_lm, parse_fecha_columna_ia as _pfc_lm

        with db_conn() as conn_dnp:
            df_ia_lm = _madres_repo.fetch_inseminacion_for_listado_dnp(conn_dnp)
            df_na_lm = _madres_repo.fetch_nacimientos_dataframe(conn_dnp)
        df_ia_lm.columns = [_nh_lista_madres(c) for c in df_ia_lm.columns]
        df_na_lm.columns = [_nh_lista_madres(c) for c in df_na_lm.columns]
        if "madre" in df_ia_lm.columns and "fecha" in df_ia_lm.columns:
            df_ia_lm["fecha"] = df_ia_lm["fecha"].apply(_pfc_lm)
            df_na_lm["fecha"] = df_na_lm["fecha"].apply(_pfc_lm)
            for _c in ("fecha_destete", "fechadestete"):
                if _c in df_na_lm.columns:
                    df_na_lm[_c] = df_na_lm[_c].apply(_pfc_lm)
            df_ia_lm["madre_num"] = pd.to_numeric(
                df_ia_lm["madre"].astype(str).str.extract(r"(\d+)", expand=False), errors="coerce"
            )
            df_na_lm["madre_num"] = pd.to_numeric(
                df_na_lm["madre"].astype(str).str.extract(r"(\d+)", expand=False), errors="coerce"
            )
            df_dnp_lm = _calc_dnp_lm(df_ia_lm, df_na_lm)
            dnp_por_num = {}
            for _mn, _sub in df_dnp_lm.groupby("madre_num"):
                try:
                    if pd.isna(_mn):
                        continue
                    _nk = int(float(_mn))
                except (TypeError, ValueError):
                    continue
                dnp_por_num[_nk] = int(
                    pd.to_numeric(_sub["dnp_ia"], errors="coerce").fillna(0).sum()
                )
            for _mk in list(madres_info.keys()):
                _m = _re.search(r"(\d+)", str(_mk))
                if not _m:
                    continue
                _n = int(_m.group(1))
                madres_info[_mk]["dnp_total"] = int(dnp_por_num.get(_n, 0))
    except Exception:
        pass

    total_activas = sum(
        1 for m in madres_info.values()
        if str(m.get('estado', '')).strip().lower() == 'activa'
    )
    total_retiradas = sum(
        1 for m in madres_info.values()
        if str(m.get('estado', '')).strip().lower() == 'retirada'
    )
    total_general = len(madres_info)

    madres_alerta = [
        {'madre': madre, 'dias_caidos': info['dias_caidos']}
        for madre, info in madres_info.items()
        if pd.to_numeric(info['dias_caidos'], errors='coerce') > 42
    ]

    return render_template(
        "madres_listado.html",
        madres_info=madres_info,
        madres_alerta=madres_alerta,
        total_activas=total_activas,
        total_retiradas=total_retiradas,
        total_general=total_general,
        mostrar_todas=mostrar_todas
    )


# ======================= MADRES EN MATERNIDAD (inseminaciones + 110 días) =======================
# Entrada a maternidad = 110 días después de la inseminación. Lotes organizados por semana.
def madres_maternidad():
    import pandas as pd
    from flask import render_template, current_app
    from datetime import timedelta

    DIAS_A_MATERNIDAD = 110
    SEMANAS_ATRAS = 2
    SEMANAS_ADELANTE = 12

    try:
        with db_conn() as conn:
            df_ins = _madres_repo.fetch_inseminacion_dataframe_fallback(conn)
    except Exception as e:
        current_app.logger.exception("Error leyendo tabla inseminaciones/inseminacion")
        return f"Error en madres_maternidad: {e}", 500

    if df_ins.empty:
        return render_template(
            'madres_en_maternidad.html',
            semanas=[],
            madres_por_semana={},
            conteo_por_semana={},
            total_madres=0,
            info_texto='Entrada a maternidad = 110 días después de la inseminación'
        )

    df = df_ins.copy()
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

    col_fecha = 'fecha' if 'fecha' in df.columns else 'fecha_inseminacion'
    if col_fecha not in df.columns:
        return "No se encontró columna de fecha en 'inseminaciones'", 500

    if 'madre' not in df.columns:
        df['madre'] = ''

    df['fecha_inseminacion'] = pd.to_datetime(df[col_fecha], errors='coerce', dayfirst=True)
    df = df[df['fecha_inseminacion'].notna()].copy()

    df['madre'] = (
        df['madre'].astype(str)
        .str.extract(r'(\d+)', expand=False)
        .fillna('')
    )
    df = df[df['madre'] != '']
    df = df[~df['madre'].astype(str).str.lower().str.contains(r'resumen|total|semanal|mensual|anual', na=False)]

    df['fecha_entrada_maternidad'] = df['fecha_inseminacion'] + pd.Timedelta(days=DIAS_A_MATERNIDAD)

    hoy = pd.Timestamp.now().normalize()
    fecha_desde = hoy - timedelta(days=SEMANAS_ATRAS * 7)
    fecha_hasta = hoy + timedelta(days=SEMANAS_ADELANTE * 7)
    df = df[(df['fecha_entrada_maternidad'] >= fecha_desde) & (df['fecha_entrada_maternidad'] <= fecha_hasta)].copy()

    if df.empty:
        return render_template(
            'madres_en_maternidad.html',
            semanas=[],
            madres_por_semana={},
            conteo_por_semana={},
            total_madres=0,
            info_texto=f'Entrada a maternidad = 110 días después de la inseminación (ventana: {SEMANAS_ATRAS} semanas atrás, {SEMANAS_ADELANTE} adelante)'
        )

    iso = df['fecha_entrada_maternidad'].dt.isocalendar()
    df['anio_iso'] = iso['year'].astype(int)
    df['sem_iso'] = iso['week'].astype(int)
    df['anio_semana'] = df['anio_iso'].astype(str) + '-S' + df['sem_iso'].astype(str).str.zfill(2)

    semanas_df = (
        df[['anio_iso', 'sem_iso', 'anio_semana']]
        .drop_duplicates()
        .sort_values(['anio_iso', 'sem_iso'])
    )
    semanas_lista = semanas_df['anio_semana'].tolist()

    madres_por_semana = {}
    conteo_por_semana = {}

    for s in semanas_lista:
        bloque = df[df['anio_semana'] == s].sort_values('fecha_entrada_maternidad').copy()
        bloque['fecha_str'] = pd.to_datetime(bloque['fecha_entrada_maternidad'], errors='coerce').dt.strftime('%d/%m/%Y')
        madres_por_semana[s] = [
            {
                'madre': str(row.madre),
                'fecha_entrada': row.fecha_entrada_maternidad,
                'fecha_str': str(row.fecha_str) if pd.notna(row.fecha_str) and 'nan' not in str(row.fecha_str).lower() else ''
            }
            for _, row in bloque[['madre', 'fecha_entrada_maternidad', 'fecha_str']].iterrows()
        ]
        conteo_por_semana[s] = len(madres_por_semana[s])

    total_madres = sum(conteo_por_semana.values())

    return render_template(
        'madres_en_maternidad.html',
        semanas=semanas_lista,
        madres_por_semana=madres_por_semana,
        conteo_por_semana=conteo_por_semana,
        total_madres=total_madres,
        info_texto='Entrada a maternidad = 110 días después de la inseminación. Lotes por semana.'
    )

def mostrar_ficha_madre(nombre):
    # Si prefieres redirect visual:
    # return redirect(url_for('madre_ficha', nombre=nombre))
    # o simplemente reutilizar la función:
    return madre_ficha(nombre)


# ======================= EDITAR INFO MADRE (SQL) =======================
def editar_info_madre(madre):
    import pandas as pd
    from flask import request, redirect, url_for, render_template

    madre = str(madre).strip()

    # ======================== GET: mostrar formulario ========================
    if request.method == 'GET':
        try:
            with db_conn() as conn:
                df = _madres_repo.fetch_madre_row_by_name(conn, madre)
        except Exception as e:
            return f"❌ Error al leer madre desde BD: {e}", 500

        if df.empty:
            # Madre no encontrada: dejo campos vacíos
            values = {"fecha_ingreso": "", "genetica": "", "estado": ""}
        else:
            df.columns = df.columns.str.strip().str.lower()
            row = df.iloc[0]

            # Buscar nombres reales de columnas (más robusto)
            col_fecha = next((c for c in df.columns if 'fecha' in c and 'ingreso' in c), None)
            col_gen   = 'genetica' if 'genetica' in df.columns else None
            col_est   = 'estado'   if 'estado'   in df.columns else None

            values = {
                "fecha_ingreso": str(row.get(col_fecha, "") if col_fecha else ""),
                "genetica":      str(row.get(col_gen, "")   if col_gen   else ""),
                "estado":        str(row.get(col_est, "")   if col_est   else ""),
            }

        return render_template('editar_madre.html', madre=madre, values=values)

    # ======================== POST: guardar cambios ========================
    if request.method == 'POST':
        v_fecha  = (request.form.get('fecha_ingreso') or "").strip()
        v_gen    = (request.form.get('genetica') or "").strip()
        v_estado = (request.form.get('estado') or "").strip()

        try:
            with db_conn() as conn:
                cur = conn.cursor()

                # Columnas visibles según search_path (current_schema), no solo public.
                cur.execute(
                    """
                    SELECT column_name FROM information_schema.columns
                    WHERE table_schema = current_schema() AND table_name = 'madres'
                    """
                )
                info_cols = cur.fetchall()
                existentes = {str(col[0]).strip().lower() for col in info_cols}

                tiene_fecha  = 'fecha_ingreso' in existentes
                tiene_gen    = 'genetica' in existentes
                tiene_estado = 'estado' in existentes

                # Construir dinámicamente el UPDATE solo con las columnas que existan
                set_clauses = []
                params = []

                if tiene_fecha:
                    set_clauses.append("fecha_ingreso = COALESCE(%s, fecha_ingreso)")
                    params.append(v_fecha or None)

                if tiene_gen:
                    set_clauses.append("genetica = COALESCE(%s, genetica)")
                    params.append(v_gen or None)

                if tiene_estado:
                    set_clauses.append("estado = COALESCE(%s, estado)")
                    params.append(v_estado or None)

                # Si no hay ninguna columna para actualizar, simplemente salgo sin tocar nada
                if set_clauses:
                    params.append(madre)
                    sql = f"UPDATE madres SET {', '.join(set_clauses)} WHERE madre = %s"
                    cur.execute(sql, params)

        except Exception as e:
            return f"❌ Error al actualizar madre en BD: {e}", 500

        # Redirijo a la ficha de la madre
        return redirect(url_for('madre_ficha', nombre=madre))


def register_madres_routes(app):
    app.add_url_rule("/probar_alerta_madre", "probar_alerta_madre", probar_alerta_madre, methods=["GET"])
    app.add_url_rule("/debug_dnp/<int:madre_num>", "debug_dnp", debug_dnp, methods=["GET"])
    app.add_url_rule("/madres/dnp", "madres_dnp", madres_dnp, methods=["GET", "POST"])
    app.add_url_rule("/madres/<nombre>", "madre_ficha", madre_ficha, methods=["GET"])
    app.add_url_rule("/madres", "lista_madres", lista_madres, methods=["GET"])
    app.add_url_rule("/madres_maternidad", "madres_maternidad", madres_maternidad, methods=["GET"])
    app.add_url_rule("/madres_en_maternidad", "madres_maternidad", madres_maternidad, methods=["GET"])
    app.add_url_rule("/ficha_madre/<nombre>", "ver_madre", mostrar_ficha_madre, methods=["GET"])
    app.add_url_rule(
        "/editar_madre/<path:madre>",
        "editar_info_madre",
        editar_info_madre,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/madres/editar/<path:madre>",
        "editar_info_madre",
        editar_info_madre,
        methods=["GET", "POST"],
    )
