import pandas as pd
from datetime import datetime, timedelta
import os
from utils.rutas import get_log_path

def registrar_alerta(madre, tipo_alerta, mensaje):
    hoy = pd.Timestamp.today().normalize()

    # Guardar en carpeta segura
    log_dir = get_log_path()
    log_path = os.path.join(log_dir, 'alertas_log.xlsx')
    sheet_name = 'log'

    # Leer el log si existe
    if os.path.exists(log_path):
        try:
            df = pd.read_excel(log_path, sheet_name=sheet_name)
        except:
            df = pd.DataFrame(columns=['fecha', 'madre', 'tipo', 'mensaje', 'enviado'])
    else:
        df = pd.DataFrame(columns=['fecha', 'madre', 'tipo', 'mensaje', 'enviado'])

    # Asegurar columna 'enviado' existe
    if 'enviado' not in df.columns:
        df['enviado'] = False

    # Filtrar duplicados del día
    ya_enviada = (
        (df['madre'] == madre) &
        (df['tipo'] == tipo_alerta) &
        (pd.to_datetime(df['fecha']).dt.normalize() == hoy)
    ).any()

    if ya_enviada:
        return False  # Ya se envió hoy

    # Agregar nueva alerta
    nueva = {
        'fecha': hoy,
        'madre': madre,
        'tipo': tipo_alerta,
        'mensaje': mensaje,
        'enviado': False
    }
    df = pd.concat([df, pd.DataFrame([nueva])], ignore_index=True)

    # Limpiar alertas viejas (>90 días)
    limite = hoy - timedelta(days=90)
    df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
    df = df[df['fecha'] >= limite]

    # Guardar log
    with pd.ExcelWriter(log_path, mode='a', if_sheet_exists='replace', engine='openpyxl') as writer:
        df.to_excel(writer, sheet_name=sheet_name, index=False)

    return True  # Se registró correctamente
