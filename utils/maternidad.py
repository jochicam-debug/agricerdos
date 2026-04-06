import pandas as pd
from datetime import datetime, timedelta
from utils.alertas import registrar_alerta
from utils.whatsapp import enviar_whatsapp
from utils.log_alertas import registrar_envio_alerta

EXCEL_PATH = 'data/agricerdos.xlsx'
DIA_HOY = pd.Timestamp.today().normalize()
UMBRAL_DIAS = 5  # días antes del parto para avisar

def verificar_madres_a_maternidad():
    try:
        df = pd.read_excel(EXCEL_PATH, sheet_name='Inseminacion')
        df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
        df = df.dropna(subset=['madre', 'fecha'])

        # Convertir fecha de inseminación
        df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
        df = df[df['fecha'].notna()]

        # Calcular fecha estimada de parto
        df['fecha_parto_estimada'] = df['fecha'] + pd.Timedelta(days=115)
        df['dias_para_parto'] = (df['fecha_parto_estimada'] - DIA_HOY).dt.days

        # Filtrar madres con parto en <= UMBRAL_DIAS
        df_alerta = df[(df['dias_para_parto'] <= UMBRAL_DIAS) & (df['dias_para_parto'] >= 0)]

        for _, row in df_alerta.iterrows():
            madre = row['madre']
            f_parto = row['fecha_parto_estimada'].strftime("%d/%m/%Y")
            mensaje = f"🚺 La madre {madre} debe ingresar a maternidad. Parto estimado: {f_parto}."

            if registrar_alerta(madre, 'maternidad', mensaje):
                numero_destino = enviar_whatsapp(mensaje, tipo_alerta='maternidad')
                registrar_envio_alerta(
                    madre=madre,
                    tipo_alerta='maternidad',
                    numero=numero_destino,
                    mensaje=mensaje
                )
                print(f"✅ Alerta enviada: {mensaje}")
            else:
                print(f"⏩ Alerta ya registrada hoy para madre {madre}")

    except Exception as e:
        print(f"❌ Error al verificar alertas de maternidad: {e}")
