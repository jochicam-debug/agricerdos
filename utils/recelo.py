import pandas as pd
from datetime import datetime, timedelta
from utils.alertas import registrar_alerta
from whatsapp import enviar_whatsapp  # ✅ CORREGIDO
from utils.log_alertas import registrar_envio_alerta

EXCEL_PATH = 'data/agricerdos.xlsx'
DIA_HOY = pd.Timestamp.today().normalize()

def primer_lunes_de_semana(fecha):
    return fecha - timedelta(days=fecha.weekday())

def verificar_alertas_recelo():
    try:
        df = pd.read_excel(EXCEL_PATH, sheet_name='Inseminacion')
        df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

        df = df.dropna(subset=['madre', 'fecha'])
        df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
        df = df[df['fecha'].notna()]

        # Calcular fecha de recelo esperada
        df['fecha_recelo'] = df['fecha'] + pd.Timedelta(days=21)
        df['lunes_recelo'] = df['fecha_recelo'].apply(primer_lunes_de_semana)

        # Filtrar si hoy es ese lunes
        df_alerta = df[df['lunes_recelo'] == DIA_HOY]

        for _, row in df_alerta.iterrows():
            madre = row['madre']
            fecha_insem = row['fecha'].strftime('%d/%m/%Y')
            mensaje = f"⚠️ Revisar madre {madre} por posible recelo esta semana (inseminada el {fecha_insem})."

            if registrar_alerta(madre, 'recelo', mensaje):
                numero_destino = enviar_whatsapp(mensaje, tipo_alerta='recelo')
                registrar_envio_alerta(
                    madre=madre,
                    tipo_alerta='recelo',
                    numero=numero_destino,
                    mensaje=mensaje
                )
                print(f"✅ Alerta de recelo enviada para {madre}")
            else:
                print(f"⏩ Ya enviada hoy para {madre}")

    except Exception as e:
        print(f"❌ Error al verificar recelos: {e}")
