import pandas as pd
from datetime import datetime, timedelta, time
import json
import os
from utils.alertas import registrar_alerta

EXCEL_PATH = 'data/agricerdos.xlsx'
JSON_PATH = 'config/alertas_programadas.json'
DIA_HOY = pd.Timestamp.today().normalize()


def _hora_envio_desde_config(val, default_h=9, default_m=0):
    if val is None:
        return time(default_h, default_m)
    s = str(val).strip()
    if not s:
        return time(default_h, default_m)
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(s[:8], fmt).time()
        except ValueError:
            continue
    return time(default_h, default_m)


def verificar_alertas_personalizadas():
    if not os.path.exists(JSON_PATH):
        return

    try:
        with open(JSON_PATH, 'r') as f:
            alertas_config = json.load(f)
    except Exception as e:
        print(f"❌ Error al leer configuración de alertas personalizadas: {e}")
        return

    for alerta in alertas_config:
        try:
            hora_lim = _hora_envio_desde_config(alerta.get("hora_envio"))
            if datetime.now().time() < hora_lim:
                continue

            hoja = alerta['hoja']
            columna_fecha = alerta['columna_fecha']
            dias_antes = int(alerta['dias_antes'])
            mensaje = alerta['mensaje']
            tipo_alerta = alerta['alerta']

            df = pd.read_excel(EXCEL_PATH, sheet_name=hoja)
            df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

            if columna_fecha.lower() not in df.columns:
                print(f"⚠️ La columna '{columna_fecha}' no está en la hoja '{hoja}'")
                continue

            df[columna_fecha] = pd.to_datetime(df[columna_fecha], errors='coerce')
            df = df[df[columna_fecha].notna()]

            df['dias_para_evento'] = (df[columna_fecha] - DIA_HOY).dt.days
            df_alerta = df[(df['dias_para_evento'] <= dias_antes) & (df['dias_para_evento'] >= 0)]

            for _, row in df_alerta.iterrows():
                identificador = str(row.get('madre', row.get('lote', 'Desconocido')))
                fecha_evento = row[columna_fecha].strftime('%d/%m/%Y')
                msg = mensaje.replace('{madre}', identificador).replace('{fecha}', fecha_evento)

                if registrar_alerta(identificador, tipo_alerta, msg):
                    print(f"✅ Alerta personalizada enviada: {msg}")
                else:
                    print(f"⏩ Ya enviada hoy para {identificador} ({tipo_alerta})")

        except Exception as e:
            print(f"❌ Error al procesar alerta personalizada: {e}")
