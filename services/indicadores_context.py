"""Contexto de datos para /indicadores y PDF de indicadores."""

from db.connection import db_conn
from repositories.indicadores_context_reads import (
    read_inseminacion_df,
    read_nacimientos_df,
    read_objetivos_df,
)

def obtener_contexto_indicadores():
    """
    Versión migrada a SQL:
    - lee nacimientos, inseminacion y objetivos desde la base
    - limpia filas de resumen / basura / duplicadas probables
    - corrige anclajes de fechas para:
        * nacidos por mes -> últimos 30 días desde la última fecha válida con nacidos
        * destetados por mes -> últimos 30 días desde la última fecha válida con destetados
        * nacidos por semana -> última semana cerrada con datos
    """
    import re
    import unicodedata
    import numpy as np
    import pandas as pd
    from datetime import datetime, timedelta

    def safe_round(v, d=2):
        try:
            return round(float(v), d)
        except Exception:
            return None

    def _norm_cols(df):
        df = df.copy()
        df.columns = (
            df.columns
              .astype(str)
              .str.strip()
              .str.lower()
              .str.normalize('NFKD')
              .str.encode('ascii', 'ignore')
              .str.decode('utf-8')
              .str.replace(' ', '_')
        )
        return df

    def _norm_id(x):
        s = str(x).strip()
        s = ''.join(
            c for c in unicodedata.normalize('NFKD', s)
            if not unicodedata.combining(c)
        )
        s = s.upper()
        if re.fullmatch(r'\d+(\.0+)?', s):
            try:
                s = str(int(float(s)))
            except Exception:
                pass
        s = re.sub(r'[^0-9A-Z]', '', s)
        if re.fullmatch(r'\d+', s or ''):
            s = s.lstrip('0') or '0'
        return s

    def _marca_ok(dfx):
        if dfx.empty or 'fecha_ins' not in dfx.columns or 'fecha_nac' not in dfx.columns:
            return pd.Series(False, index=dfx.index)
        dif = dfx['fecha_nac'] - dfx['fecha_ins']
        return dif.between(pd.Timedelta(days=GEST_MIN), pd.Timedelta(days=GEST_MAX))

    def _ventana(df, dias):
        if df.empty:
            return df.iloc[0:0].copy()
        ffin = df['fecha'].max()
        return df[(df['fecha'] >= ffin - pd.Timedelta(days=dias)) &
                  (df['fecha'] <= ffin)].copy()

    def _parse_num_series(df, col):
        if col not in df.columns:
            return pd.Series(dtype='float64')
        s = (
            df[col].astype(str)
                  .str.replace(',', '.', regex=False)
                  .str.replace(' ', '', regex=False)
        )
        return pd.to_numeric(s, errors='coerce')

    def _sum_ultimos_dias_anclado(df, fecha_col, valor_col, dias, condicion_valida=None):
        if df.empty or fecha_col not in df.columns or valor_col not in df.columns:
            return 0, None, None

        work = df.copy()
        work = work[pd.notna(work[fecha_col])].copy()
        work[valor_col] = pd.to_numeric(work[valor_col], errors='coerce')

        if condicion_valida is not None:
            work = work[condicion_valida(work)].copy()

        if work.empty:
            return 0, None, None

        ffin = work[fecha_col].max()
        ini = ffin - pd.Timedelta(days=dias)
        total = work.loc[
            (work[fecha_col] >= ini) & (work[fecha_col] <= ffin),
            valor_col
        ].sum()

        return int(total), ini, ffin

    def _ultima_semana_cerrada_con_datos(df, fecha_col, valor_col):
        """
        Devuelve la última semana cerrada con datos:
        - si la última fecha válida cae en domingo, usa esa misma semana
        - si no, usa la semana anterior completa
        """
        if df.empty or fecha_col not in df.columns or valor_col not in df.columns:
            return 0, None, None, None

        work = df.copy()
        work = work[pd.notna(work[fecha_col])].copy()
        work[valor_col] = pd.to_numeric(work[valor_col], errors='coerce')
        work = work[work[valor_col] > 0].copy()

        if work.empty:
            return 0, None, None, None

        ultima_fecha = pd.Timestamp(work[fecha_col].max()).normalize()
        ini_sem_ultima = ultima_fecha - pd.Timedelta(days=ultima_fecha.weekday())

        if ultima_fecha.weekday() == 6:  # domingo
            ini_sem_ref = ini_sem_ultima
        else:
            ini_sem_ref = ini_sem_ultima - pd.Timedelta(days=7)

        fin_sem_ref = ini_sem_ref + pd.Timedelta(days=6)

        total = work.loc[
            (work[fecha_col] >= ini_sem_ref) &
            (work[fecha_col] <= fin_sem_ref),
            valor_col
        ].sum()

        rango = f"{ini_sem_ref.strftime('%d/%m/%Y')}–{fin_sem_ref.strftime('%d/%m/%Y')}"
        return int(total), ini_sem_ref, fin_sem_ref, rango

    def _limpiar_nacimientos(df):
        """
        Limpieza agresiva:
        - elimina filas de resumen / subtotal / promedio / objetivo
        - elimina madres vacías o IDs absurdos
        - elimina valores imposibles
        - intenta reducir duplicados obvios
        """
        if df.empty:
            return df.copy()

        out = df.copy()

        if 'madre' not in out.columns:
            raise ValueError(f"No se encontró columna 'madre' en tabla nacimientos. Columnas: {list(out.columns)}")

        madre_raw = out['madre'].astype(str).fillna('').str.strip()

        patron_basura = (
            r'resumen|total|subtotal|promedio|objetivo|acumulado|general|'
            r'anual|mensual|semanal|semana|mes|ano|año|trimestre|semestre|'
            r'pariciones|nacidos|destetados|indicador|kpi|meta|prom\.|tot\.'
        )

        mask_texto_basura = madre_raw.str.contains(
            patron_basura,
            case=False,
            na=False,
            regex=True
        )

        mask_vacia = madre_raw.eq('') | madre_raw.eq('nan') | madre_raw.eq('none') | madre_raw.eq('null')

        out['madre'] = madre_raw.map(_norm_id)

        mask_id_invalido = (
            out['madre'].astype(str).str.len() < 2
        ) | (
            out['madre'].astype(str).isin(['0', '00', '000', 'NONE', 'NAN'])
        )

        out = out[~(mask_texto_basura | mask_vacia | mask_id_invalido)].copy()

        if 'nacidos_vivos' in out.columns:
            out = out[
                out['nacidos_vivos'].isna() |
                ((out['nacidos_vivos'] >= 0) & (out['nacidos_vivos'] <= 30))
            ].copy()

        if 'destetados' in out.columns:
            out = out[
                out['destetados'].isna() |
                ((out['destetados'] >= 0) & (out['destetados'] <= 30))
            ].copy()

        if 'peso_camada' in out.columns:
            out = out[
                out['peso_camada'].isna() |
                ((out['peso_camada'] >= 0) & (out['peso_camada'] <= 80))
            ].copy()

        if 'peso_promedio' in out.columns:
            out = out[
                out['peso_promedio'].isna() |
                ((out['peso_promedio'] >= 0.3) & (out['peso_promedio'] <= 3.5))
            ].copy()

        if 'nacidos_vivos' in out.columns and 'destetados' in out.columns:
            out = out[
                out['nacidos_vivos'].isna() |
                out['destetados'].isna() |
                (out['destetados'] <= out['nacidos_vivos'] + 5)
            ].copy()

        # Reducir duplicados obvios
        subset_dups = [c for c in ['madre', 'fecha', 'nacidos_vivos', 'destetados', 'peso_camada', 'peso_promedio'] if c in out.columns]
        if subset_dups:
            out = out.drop_duplicates(subset=subset_dups, keep='first').copy()

        # Debug útil en consola
        if {'madre', 'fecha'}.issubset(out.columns):
            dup = out.groupby(['madre', 'fecha']).size().reset_index(name='cant')
            dup = dup[dup['cant'] > 1].sort_values('cant', ascending=False)
            if not dup.empty:
                print("⚠️ Duplicados detectados en nacimientos (top 20):")
                print(dup.head(20).to_string(index=False))

        return out

    GEST_MIN = 110
    GEST_MAX = 120
    hoy = datetime.today()

    # ===================== NACIMIENTOS DESDE SQL =====================
    with db_conn() as conn:
        df_nac = read_nacimientos_df(conn)

    df_nac = _norm_cols(df_nac)

    if 'fecha' not in df_nac.columns:
        raise ValueError(f"No se encontró columna 'fecha' en tabla nacimientos. Columnas: {list(df_nac.columns)}")

    df_nac['fecha'] = pd.to_datetime(df_nac['fecha'], errors='coerce', dayfirst=True)
    df_nac.dropna(subset=['fecha'], inplace=True)

    for c in ['nacidos_vivos', 'destetados', 'peso_camada', 'peso_promedio']:
        if c in df_nac.columns:
            df_nac[c] = _parse_num_series(df_nac, c)

    df_nac = _limpiar_nacimientos(df_nac)

    print(f"📌 Nacimientos depurados: {len(df_nac)} filas válidas")

    # ===================== Lechones viables / no viables por peso =====================
    def _parse_pesos_obs(texto):
        if texto is None:
            return []
        s = str(texto)
        nums = re.findall(r'\d+(?:[.,]\d+)?', s)
        vals = []
        for n in nums:
            try:
                v = float(n.replace(',', '.'))
                if 0.3 <= v <= 3.5:
                    vals.append(v)
            except Exception:
                pass
        return vals

    obs_col = next(
        (c for c in ['observaciones', 'observacion', 'obs', 'notas', 'nota'] if c in df_nac.columns),
        None
    )

    def _peso_promedio_evento(row):
        if obs_col:
            pesos = _parse_pesos_obs(row.get(obs_col))
            if len(pesos) > 0:
                return float(np.mean(pesos))

        pv = row.get('peso_promedio', None)
        if pv is not None and str(pv).strip() != '':
            try:
                return float(pv)
            except Exception:
                pass

        nv = row.get('nacidos_vivos', None)
        pc = row.get('peso_camada', None)
        try:
            nv_ = float(nv)
            pc_ = float(pc)
            if np.isfinite(nv_) and np.isfinite(pc_) and nv_ > 0:
                return pc_ / nv_
        except Exception:
            return None
        return None

    base_viab = df_nac.copy()
    base_viab = base_viab[pd.notna(base_viab['fecha'])].copy()
    if 'nacidos_vivos' in base_viab.columns:
        base_viab['nv_ok'] = base_viab['nacidos_vivos'].fillna(0)
    else:
        base_viab['nv_ok'] = 0
    base_viab = base_viab[base_viab['nv_ok'] > 0].copy()
    base_viab['peso_prom_evento'] = base_viab.apply(_peso_promedio_evento, axis=1)
    base_viab = base_viab[pd.notna(base_viab['peso_prom_evento'])].copy()

    def _sumas_en(dfw):
        if dfw.empty:
            return 0, 0, 0
        viables = dfw.loc[dfw['peso_prom_evento'] >= 1.0, 'nv_ok'].sum()
        no_viables = dfw.loc[dfw['peso_prom_evento'] < 1.0, 'nv_ok'].sum()
        total = dfw['nv_ok'].sum()
        return int(viables), int(no_viables), int(total)

    def _pct(a, b):
        return safe_round(100.0 * a / b, 2) if b else None

    win30 = _ventana(base_viab, 30)
    win90 = _ventana(base_viab, 90)
    win180 = _ventana(base_viab, 180)
    winAll = base_viab

    v30, nv30, t30 = _sumas_en(win30)
    v90, nv90, t90 = _sumas_en(win90)
    v180, nv180, t180 = _sumas_en(win180)
    vAll, nvAll, tAll = _sumas_en(winAll)

    kpis_lechones = dict(
        lechones_viables_30d=v30,
        lechones_no_viables_30d=nv30,
        lechones_total_30d=t30,
        lechones_viables_trim=v90,
        lechones_no_viables_trim=nv90,
        lechones_total_trim=t90,
        lechones_viables_sem=v180,
        lechones_no_viables_sem=nv180,
        lechones_total_sem=t180,
        lechones_viables_total=vAll,
        lechones_no_viables_total=nvAll,
        lechones_total_total=tAll,
        lechones_viables_pct_30d=_pct(v30, t30),
        lechones_no_viables_pct_30d=_pct(nv30, t30),
        lechones_viables_pct_trim=_pct(v90, t90),
        lechones_no_viables_pct_trim=_pct(nv90, t90),
        lechones_viables_pct_sem=_pct(v180, t180),
        lechones_no_viables_pct_sem=_pct(nv180, t180),
        lechones_viables_pct_total=_pct(vAll, tAll),
        lechones_no_viables_pct_total=_pct(nvAll, tAll),
    )

    # ===================== INSEMINACIONES DESDE SQL =====================
    with db_conn() as conn:
        df_ins = read_inseminacion_df(conn)

    df_ins = _norm_cols(df_ins)

    cand_madre = ['madre', 'hembra', 'id_madre', 'id_hembra', 'cerda', 'idcerda', 'sow']
    cand_fecha = ['fecha', 'fecha_servicio', 'servicio', 'fecha_inseminacion', 'fechainseminacion']

    madre_col = next((c for c in cand_madre if c in df_ins.columns), None)
    fecha_col = next((c for c in cand_fecha if c in df_ins.columns), None)

    if madre_col is None or fecha_col is None:
        raise ValueError(
            f"En la tabla inseminacion falta columna de madre o de fecha. "
            f"Columnas vistas: {list(df_ins.columns)}"
        )

    df_ins[fecha_col] = pd.to_datetime(df_ins[fecha_col], errors='coerce', dayfirst=True)
    df_ins.dropna(subset=[fecha_col], inplace=True)
    df_ins['semana'] = df_ins[fecha_col].dt.to_period('W').apply(lambda r: r.start_time)
    df_ins['ins_id'] = df_ins.index
    df_ins[madre_col] = df_ins[madre_col].astype(str).fillna('').map(_norm_id)

    # ===================== INDICADORES BASE =====================
    prom_nacidos_madre = None
    if 'nacidos_vivos' in df_nac.columns:
        prom_nacidos_madre = df_nac.loc[df_nac['nacidos_vivos'] > 0, 'nacidos_vivos'].mean()

    prom_destetados_madre = None
    if 'destetados' in df_nac.columns:
        prom_destetados_madre = df_nac.loc[df_nac['destetados'] > 0, 'destetados'].mean()

    df_con_nacidos = pd.DataFrame(columns=df_nac.columns)
    if 'nacidos_vivos' in df_nac.columns:
        df_con_nacidos = df_nac[df_nac['nacidos_vivos'] > 0].copy().sort_values('fecha', ascending=False)

    prom_nacidos_30d = prom_nacidos_7d = None
    if not df_con_nacidos.empty:
        ffin_nv = df_con_nacidos.iloc[0]['fecha']
        prom_nacidos_30d = df_con_nacidos[
            (df_con_nacidos['fecha'] >= ffin_nv - timedelta(days=30)) &
            (df_con_nacidos['fecha'] <= ffin_nv)
        ]['nacidos_vivos'].mean()
        prom_nacidos_7d = df_con_nacidos[
            (df_con_nacidos['fecha'] >= ffin_nv - timedelta(days=7)) &
            (df_con_nacidos['fecha'] <= ffin_nv)
        ]['nacidos_vivos'].mean()

    df_con_destete = pd.DataFrame(columns=df_nac.columns)
    if 'destetados' in df_nac.columns:
        df_con_destete = df_nac[df_nac['destetados'] > 0].copy().sort_values('fecha', ascending=False)

    prom_destetados_30d = prom_destetados_7d = None
    if not df_con_destete.empty:
        ffin_de = df_con_destete.iloc[0]['fecha']
        prom_destetados_30d = df_con_destete[
            (df_con_destete['fecha'] >= ffin_de - timedelta(days=30)) &
            (df_con_destete['fecha'] <= ffin_de)
        ]['destetados'].mean()
        prom_destetados_7d = df_con_destete[
            (df_con_destete['fecha'] >= ffin_de - timedelta(days=7)) &
            (df_con_destete['fecha'] <= ffin_de)
        ]['destetados'].mean()

    if (
        not df_con_destete.empty and
        'nacidos_vivos' in df_con_destete.columns and
        pd.to_numeric(df_con_destete['nacidos_vivos'], errors='coerce').fillna(0).sum() > 0
    ):
        tasa_destete = (
            df_con_destete['destetados'].sum() /
            df_con_destete['nacidos_vivos'].sum()
        ) * 100
        mortalidad_lechones = 100 - tasa_destete
    else:
        tasa_destete = mortalidad_lechones = None

    peso_promedio = None
    if (
        'peso_camada' in df_nac.columns and
        'nacidos_vivos' in df_nac.columns and
        df_nac['nacidos_vivos'].fillna(0).gt(0).any()
    ):
        peso_promedio = (
            (df_nac['peso_camada'] / df_nac['nacidos_vivos'])
            .replace([np.inf, -np.inf], np.nan)
            .mean()
        )

    # ===================== NACIDOS / DESTETADOS CORREGIDOS =====================
    nacidos_mes, _, _ = _sum_ultimos_dias_anclado(
        df_nac,
        fecha_col='fecha',
        valor_col='nacidos_vivos',
        dias=30,
        condicion_valida=lambda x: x['nacidos_vivos'] > 0
    )

    nacidos_semana, _, _, rango_semana_anterior = _ultima_semana_cerrada_con_datos(
        df_nac,
        fecha_col='fecha',
        valor_col='nacidos_vivos'
    )
    if rango_semana_anterior is None:
        rango_semana_anterior = "—"

    # ===================== PARICIONES / AGRUPACIONES BASE =====================
    df_nac['mes'] = df_nac['fecha'].dt.to_period('M')
    df_nac['semana'] = df_nac['fecha'].dt.to_period('W').apply(lambda r: r.start_time)

    serie_mensual_eventos = (
        df_nac.groupby('mes').size().sort_index()
        if not df_nac.empty else pd.Series(dtype='int64')
    )

    pariciones_mes_ultimo = int(serie_mensual_eventos.iloc[-1]) if len(serie_mensual_eventos) > 0 else None
    prom_par_mes_total = safe_round(serie_mensual_eventos.mean(), 2) if len(serie_mensual_eventos) > 0 else None
    prom_par_mes_trim = safe_round(serie_mensual_eventos.tail(3).mean(), 2) if len(serie_mensual_eventos) > 0 else None
    prom_par_mes_semestre = safe_round(serie_mensual_eventos.tail(6).mean(), 2) if len(serie_mensual_eventos) > 0 else None
    prom_par_mes_anio = safe_round(serie_mensual_eventos.tail(12).mean(), 2) if len(serie_mensual_eventos) > 0 else None

    prom_eventos_mes = pariciones_mes_ultimo
    prom_eventos_trim = prom_par_mes_trim
    prom_eventos_sem = prom_par_mes_semestre
    prom_eventos_anio = prom_par_mes_anio

    prom_historico_nacidos_mes = None
    prom_historico_nacidos_semana = None
    if 'nacidos_vivos' in df_nac.columns:
        prom_historico_nacidos_mes = df_nac.groupby('mes')['nacidos_vivos'].sum().mean()
        prom_historico_nacidos_semana = df_nac.groupby('semana')['nacidos_vivos'].sum().mean()

    dfd = pd.DataFrame()
    prom_historico_destetados_mes = None
    if 'destetados' in df_nac.columns:
        dfd = df_nac[df_nac['destetados'] > 0].copy()
        if not dfd.empty:
            dfd['mes'] = dfd['fecha'].dt.to_period('M')
            prom_historico_destetados_mes = dfd.groupby('mes')['destetados'].sum().mean()

    destetados_mes, _, _ = _sum_ultimos_dias_anclado(
        df_nac,
        fecha_col='fecha',
        valor_col='destetados',
        dias=30,
        condicion_valida=lambda x: x['destetados'] > 0
    )
    if destetados_mes == 0 and dfd.empty:
        destetados_mes = None

    print(f"📌 Indicadores depurados -> nacidos_mes: {nacidos_mes}, nacidos_semana: {nacidos_semana}, destetados_mes: {destetados_mes}")

    # ===================== INSEMINACIONES – PROMEDIOS SEMANALES =====================
    cantidad_col = 'cantidad' if 'cantidad' in df_ins.columns else None

    def _agrupa_semana(dfx):
        return (
            dfx.groupby('semana')[cantidad_col].sum()
            if cantidad_col else dfx.groupby('semana').size()
        )

    serie_hist = _agrupa_semana(df_ins)
    prom_ins_sem_total = safe_round(serie_hist.mean(), 2) if not serie_hist.empty else None

    def prom_ins_semanal_en_ventana(dfx, meses):
        if dfx.empty:
            return None
        ffin = dfx[fecha_col].max()
        ini = ffin - pd.DateOffset(months=meses)
        fil = dfx[(dfx[fecha_col] > ini) & (dfx[fecha_col] <= ffin)]
        if fil.empty:
            return None
        return _agrupa_semana(fil).mean()

    prom_ins_sem_mes = safe_round(prom_ins_semanal_en_ventana(df_ins, 1), 2)
    prom_ins_sem_trim = safe_round(prom_ins_semanal_en_ventana(df_ins, 3), 2)
    prom_ins_sem_semestre = safe_round(prom_ins_semanal_en_ventana(df_ins, 6), 2)
    prom_ins_sem_anio = safe_round(prom_ins_semanal_en_ventana(df_ins, 12), 2)

    # ===================== CRUCE PREÑEZ (ins->nac) =====================
    nac = df_nac[['madre', 'fecha']].rename(columns={'fecha': 'fecha_nac'}).copy()
    ins = df_ins[[madre_col, fecha_col, 'ins_id']].rename(
        columns={madre_col: 'madre', fecha_col: 'fecha_ins'}
    ).copy()

    cruz = ins.merge(nac, on='madre', how='left')
    cruz['dif_dias'] = (cruz['fecha_nac'] - cruz['fecha_ins']).dt.days
    cruz['dif_dias'] = pd.to_numeric(cruz['dif_dias'], errors='coerce').astype('Int64')

    mask_match = cruz['dif_dias'].between(GEST_MIN, GEST_MAX, inclusive='both')
    matches = cruz[mask_match].copy()
    if not matches.empty:
        matches = (
            matches
            .sort_values(['ins_id', 'dif_dias'], ascending=[True, True])
            .groupby('ins_id', as_index=False)
            .first()
        )

    debug_preniez = []
    mask_casi = cruz['dif_dias'].between(90, 130, inclusive='both') & ~mask_match
    candidatos_amp = cruz[mask_casi].copy()
    if not candidatos_amp.empty:
        candidatos_amp['dist115'] = (candidatos_amp['dif_dias'] - 115).abs()
        cand = (
            candidatos_amp
            .sort_values(['ins_id', 'dist115'])
            .groupby('ins_id', as_index=False)
            .first()
        )
        debug_preniez = (
            cand.sort_values('dist115')[['madre', 'fecha_ins', 'fecha_nac', 'dif_dias', 'dist115']]
            .head(80)
            .to_dict(orient='records')
        )

    # ===================== ANCLAJE =====================
    ancla_mes = None
    ancla_fecha = None
    if isinstance(matches, pd.DataFrame) and not matches.empty:
        ancla_fecha = matches['fecha_nac'].max()
        if pd.notnull(ancla_fecha):
            ancla_mes = ancla_fecha.to_period('M')

    def _rango_anclado(df, ancla_fecha, meses):
        if ancla_fecha is None or df.empty:
            return df.iloc[0:0].copy()
        start = pd.Timestamp(ancla_fecha.replace(day=1))
        fin_period = (start.to_period('M') + (meses - 1)).to_timestamp('M')
        return df[(df['fecha'] >= start) & (df['fecha'] <= fin_period)].copy()

    eventos_mes_anclado_1 = prom_eventos_mes_anclado_1 = None
    eventos_mes_anclado_3 = prom_eventos_mes_anclado_3 = None
    eventos_mes_anclado_6 = prom_eventos_mes_anclado_6 = None
    if ancla_fecha is not None:
        d1 = _rango_anclado(df_nac[['fecha']].copy(), ancla_fecha, 1)
        if not d1.empty:
            eventos_mes_anclado_1 = int(d1.shape[0])
            prom_eventos_mes_anclado_1 = safe_round(eventos_mes_anclado_1 / 1.0, 2)

        d3 = _rango_anclado(df_nac[['fecha']].copy(), ancla_fecha, 3)
        if not d3.empty:
            eventos_mes_anclado_3 = int(d3.shape[0])
            prom_eventos_mes_anclado_3 = safe_round(eventos_mes_anclado_3 / 3.0, 2)

        d6 = _rango_anclado(df_nac[['fecha']].copy(), ancla_fecha, 6)
        if not d6.empty:
            eventos_mes_anclado_6 = int(d6.shape[0])
            prom_eventos_mes_anclado_6 = safe_round(eventos_mes_anclado_6 / 6.0, 2)

    # ===================== TASAS DE PREÑEZ =====================
    def tasa_mensual_promedio_por_rango(start_days, end_days):
        hoy_norm = pd.Timestamp.today().normalize()
        ini = hoy_norm - pd.Timedelta(days=end_days)
        fin = hoy_norm - pd.Timedelta(days=start_days)
        ins_win = ins[(ins['fecha_ins'] >= ini) & (ins['fecha_ins'] <= fin)].copy()
        if ins_win.empty:
            return None
        ins_win['mes'] = ins_win['fecha_ins'].dt.to_period('M')
        tasas = []
        for _, dfx in ins_win.groupby('mes'):
            tmp = dfx.merge(nac, on='madre', how='left')
            tmp['ok'] = _marca_ok(tmp)
            ok_por_ins = tmp.groupby('ins_id').agg(has_ok=('ok', 'any'))['has_ok']
            if len(ok_por_ins) > 0:
                tasas.append(100.0 * ok_por_ins.mean())
        return safe_round(float(np.mean(tasas)), 2) if tasas else None

    tasa_preniez_sem_mes = tasa_mensual_promedio_por_rango(114, 144)
    tasa_preniez_sem_trim = tasa_mensual_promedio_por_rango(114, 174)
    tasa_preniez_sem_semestre = tasa_mensual_promedio_por_rango(114, 204)

    def tasa_historica_promedio_mensual():
        anchor = pd.Timestamp.today().normalize() - pd.Timedelta(days=114)
        ins_hist = ins[ins['fecha_ins'] <= anchor].copy()
        if ins_hist.empty:
            return None
        ins_hist['mes'] = ins_hist['fecha_ins'].dt.to_period('M')
        tasas = []
        for _, dfx in ins_hist.groupby('mes'):
            tmp = dfx.merge(nac, on='madre', how='left')
            tmp['ok'] = _marca_ok(tmp)
            ok_por_ins = tmp.groupby('ins_id').agg(has_ok=('ok', 'any'))['has_ok']
            if len(ok_por_ins) > 0:
                tasas.append(100.0 * ok_por_ins.mean())
        return safe_round(float(np.mean(tasas)), 2) if tasas else None

    tasa_preniez_sem_total = tasa_historica_promedio_mensual()

    # ===================== OBJETIVOS DESDE SQL =====================
    objetivo_eventos_mes = objetivo_inseminaciones_sem = objetivo_preniez_sem = None
    objetivo_nacidos_madre = objetivo_destetados_madre = None
    objetivo_nacidos_mes = objetivo_nacidos_semana = objetivo_destetados_mes = None

    objetivos_df = pd.DataFrame()
    try:
        with db_conn() as conn:
            objetivos_df = read_objetivos_df(conn)

        objetivos_df = _norm_cols(objetivos_df)

        for c in ['seccion', 'metrica', 'tipo']:
            if c in objetivos_df.columns:
                objetivos_df[c] = objetivos_df[c].astype(str).str.strip().str.lower()

        if 'valor' in objetivos_df.columns:
            objetivos_df['valor'] = (
                objetivos_df['valor'].astype(str)
                                      .str.replace(",", ".", regex=False)
                                      .astype(float)
            )

        def objetivo(metrica, tipo='promedio'):
            req = {'seccion', 'metrica', 'tipo', 'valor'}
            if not req.issubset(objetivos_df.columns):
                return None
            f = objetivos_df[
                (objetivos_df['seccion'] == 'nacimientos') &
                (objetivos_df['metrica'] == metrica.strip().lower()) &
                (objetivos_df['tipo'] == tipo.strip().lower())
            ]
            return safe_round(f['valor'].iloc[0], 2) if not f.empty else None

        def objetivo_multi(metricas, tipo='promedio'):
            req = {'seccion', 'metrica', 'tipo', 'valor'}
            if not req.issubset(objetivos_df.columns):
                return None
            f = objetivos_df[
                (objetivos_df['seccion'].isin(['nacimientos', 'reproduccion', 'reproducción', 'inseminaciones'])) &
                (objetivos_df['metrica'].isin([m.strip().lower() for m in metricas])) &
                (objetivos_df['tipo'] == tipo.strip().lower())
            ]
            return safe_round(f['valor'].iloc[0], 2) if not f.empty else None

        objetivo_nacidos_madre = objetivo('promedio nacidos vivos por madre')
        objetivo_destetados_madre = objetivo('promedio destetados por madre')
        objetivo_nacidos_mes = objetivo('nacidos vivos', tipo='mensual')
        objetivo_nacidos_semana = objetivo('nacidos vivos', tipo='semanal')
        objetivo_destetados_mes = objetivo('destetados', tipo='mensual')
        objetivo_eventos_mes = objetivo_multi(
            ['eventos', 'eventos por mes', 'partos', 'partos por mes', 'nacimientos (eventos)'],
            'mensual'
        )
        objetivo_inseminaciones_sem = objetivo_multi(
            ['inseminaciones', 'inseminaciones semanales'],
            'semanal'
        )
        objetivo_preniez_sem = objetivo_multi(
            ['tasa de preñez', 'tasa de preniez', 'preñez'],
            'semanal'
        )

    except Exception as e:
        print(f"⚠️ No se pudieron cargar objetivos desde SQL: {e}")

    # ===================== TABLA (DEBUG) Y SALIDA =====================
    tabla_preniez = []
    if isinstance(matches, pd.DataFrame) and not matches.empty:
        tmp = matches[['madre', 'fecha_ins', 'fecha_nac', 'dif_dias']].copy().sort_values('fecha_nac', ascending=False)
        tabla_preniez = tmp.head(50).to_dict(orient='records')

    ctx = dict(
        prom_nacidos_madre=safe_round(prom_nacidos_madre, 2),
        prom_nacidos_30d=safe_round(prom_nacidos_30d, 2),
        prom_nacidos_7d=safe_round(prom_nacidos_7d, 2),

        prom_destetados_madre=safe_round(prom_destetados_madre, 2),
        prom_destetados_30d=safe_round(prom_destetados_30d, 2),
        prom_destetados_7d=safe_round(prom_destetados_7d, 2),

        tasa_destete=safe_round(tasa_destete, 2),
        mortalidad_lechones=safe_round(mortalidad_lechones, 2),
        peso_promedio=safe_round(peso_promedio, 2),

        nacidos_mes=nacidos_mes,
        nacidos_semana=nacidos_semana,
        nacidos_semana_rango=rango_semana_anterior,
        prom_historico_nacidos_mes=safe_round(prom_historico_nacidos_mes, 2),
        prom_historico_nacidos_semana=safe_round(prom_historico_nacidos_semana, 2),

        destetados_mes=destetados_mes,
        prom_historico_destetados_mes=safe_round(prom_historico_destetados_mes, 2),

        pariciones_mes_ultimo=pariciones_mes_ultimo,
        prom_par_mes_total=prom_par_mes_total,
        prom_par_mes_trim=prom_par_mes_trim,
        prom_par_mes_semestre=prom_par_mes_semestre,
        prom_par_mes_anio=prom_par_mes_anio,

        prom_eventos_mes=prom_eventos_mes,
        prom_eventos_trim=prom_eventos_trim,
        prom_eventos_sem=prom_eventos_sem,
        prom_eventos_anio=prom_eventos_anio,
        objetivo_eventos_mes=objetivo_eventos_mes,

        prom_ins_sem_total=prom_ins_sem_total,
        prom_ins_sem_mes=prom_ins_sem_mes,
        prom_ins_sem_trim=prom_ins_sem_trim,
        prom_ins_sem_semestre=prom_ins_sem_semestre,
        prom_ins_sem_anio=prom_ins_sem_anio,
        objetivo_inseminaciones_sem=objetivo_inseminaciones_sem,

        tasa_preniez_sem_total=safe_round(tasa_preniez_sem_total, 2),
        tasa_preniez_sem_mes=safe_round(tasa_preniez_sem_mes, 2),
        tasa_preniez_sem_trim=safe_round(tasa_preniez_sem_trim, 2),
        tasa_preniez_sem_semestre=safe_round(tasa_preniez_sem_semestre, 2),
        objetivo_preniez_sem=objetivo_preniez_sem,

        objetivo_nacidos_madre=objetivo_nacidos_madre,
        objetivo_destetados_madre=objetivo_destetados_madre,
        objetivo_nacidos_mes=objetivo_nacidos_mes,
        objetivo_nacidos_semana=objetivo_nacidos_semana,
        objetivo_destetados_mes=objetivo_destetados_mes,

        ancla_fecha=ancla_fecha,
        ancla_mes=str(ancla_mes) if ancla_mes is not None else None,

        eventos_mes_anclado_1=eventos_mes_anclado_1,
        prom_eventos_mes_anclado_1=prom_eventos_mes_anclado_1,
        eventos_mes_anclado_3=eventos_mes_anclado_3,
        prom_eventos_mes_anclado_3=prom_eventos_mes_anclado_3,
        eventos_mes_anclado_6=eventos_mes_anclado_6,
        prom_eventos_mes_anclado_6=prom_eventos_mes_anclado_6,

        tabla_preniez=tabla_preniez,
        debug_preniez=debug_preniez,
    )

    ctx.update(kpis_lechones)
    return ctx
