import pandas as pd
from datetime import datetime, timedelta
from utils.alertas import registrar_alerta
from utils.whatsapp import enviar_whatsapp
from utils.log_alertas import registrar_envio_alerta

EXCEL_PATH = 'data/agricerdos.xlsx'
DIA_HOY = pd.Timestamp.today().normalize()

# Días máximos por etapa
ETAPAS = {
    'Destete': 30,
    'Recria': 60,
    'Terminacion': 60
}

def verificar_cambios_de_etapa():
    for etapa, dias_max in ETAPAS.items():
        try:
            df = pd.read_excel(EXCEL_PATH, sheet_name=etapa)
            df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

            if 'fecha_ingreso' not in df.columns:
                print(f"⚠️ La hoja '{etapa}' no tiene columna 'fecha_ingreso'.")
                continue

            df['fecha_ingreso'] = pd.to_datetime(df['fecha_ingreso'], errors='coerce')
            df = df[df['fecha_ingreso'].notna()]
            df['dias_en_etapa'] = (DIA_HOY - df['fecha_ingreso']).dt.days

            df_alerta = df[df['dias_en_etapa'] >= dias_max]

            for _, row in df_alerta.iterrows():
                lote = row.get('lote', 'Sin identificar')
                dias = row['dias_en_etapa']
                tipo_alerta = f'cambio_{etapa.lower()}'
                mensaje = f"⚠️ Lote {lote} lleva {dias} días en {etapa}. Superó el límite de {dias_max} días."

                if registrar_alerta(str(lote), tipo_alerta, mensaje):
                    numero_destino = enviar_whatsapp(mensaje, tipo_alerta=tipo_alerta)
                    registrar_envio_alerta(
                        madre=str(lote),
                        tipo_alerta=tipo_alerta,
                        numero=numero_destino,
                        mensaje=mensaje
                    )
                    print(f"✅ Alerta enviada: {mensaje}")
                else:
                    print(f"⏩ Ya registrada hoy para lote {lote} ({etapa})")

        except Exception as e:
            print(f"❌ Error al procesar hoja '{etapa}': {e}")
