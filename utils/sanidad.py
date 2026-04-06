import pandas as pd
from datetime import datetime, timedelta
from utils.alertas import registrar_alerta
from utils.whatsapp import enviar_whatsapp
from utils.log_alertas import registrar_envio_alerta

EXCEL_PATH = 'data/agricerdos.xlsx'
DIA_HOY = pd.Timestamp.today().normalize()

def verificar_alertas_sanidad():
    try:
        df = pd.read_excel(EXCEL_PATH, sheet_name='Sanidad')
        df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

        df = df.dropna(subset=['madre', 'fecha', 'proximo_control'])
        df['proximo_control'] = pd.to_datetime(df['proximo_control'], errors='coerce')
        df = df[df['proximo_control'].notna()]

        df_alerta = df[df['proximo_control'] == DIA_HOY]

        for _, row in df_alerta.iterrows():
            madre = row['madre']
            mensaje = f"💉 Hoy corresponde control sanitario para la madre {madre}."

            if registrar_alerta(madre, 'sanidad', mensaje):
                numero_destino = enviar_whatsapp(mensaje, tipo_alerta='sanidad')
                registrar_envio_alerta(
                    madre=madre,
                    tipo_alerta='sanidad',
                    numero=numero_destino,
                    mensaje=mensaje
                )
                print(f"✅ Alerta enviada: {mensaje}")
            else:
                print(f"⏩ Alerta ya registrada hoy para madre {madre}")

    except Exception as e:
        print(f"❌ Error al verificar alertas de sanidad: {e}")
