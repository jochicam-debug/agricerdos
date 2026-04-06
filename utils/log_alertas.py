import pandas as pd
from datetime import datetime, timedelta
import os

from utils.rutas import get_log_path

def registrar_envio_alerta(madre, tipo_alerta, numero, mensaje):
    log_dir = get_log_path()
    log_file = os.path.join(log_dir, 'historial_alertas.csv')

    ahora = datetime.now()
    hoy = ahora.strftime('%Y-%m-%d %H:%M:%S')

    nueva = pd.DataFrame([{
        'fecha_hora': hoy,
        'madre': madre,
        'tipo_alerta': tipo_alerta,
        'numero': numero,
        'mensaje': mensaje
    }])

    # Leer historial previo
    if os.path.exists(log_file):
        try:
            df = pd.read_csv(log_file)
            df['fecha_hora'] = pd.to_datetime(df['fecha_hora'], errors='coerce')
        except:
            df = pd.DataFrame(columns=['fecha_hora', 'madre', 'tipo_alerta', 'numero', 'mensaje'])
    else:
        df = pd.DataFrame(columns=['fecha_hora', 'madre', 'tipo_alerta', 'numero', 'mensaje'])

    # Limpiar registros de más de 60 días
    limite = ahora - timedelta(days=60)
    df = df[df['fecha_hora'] >= limite]

    # Agregar nueva entrada
    df = pd.concat([df, nueva], ignore_index=True)
    df.to_csv(log_file, index=False, encoding='utf-8')

    print(f"📝 Alerta registrada en historial: {tipo_alerta} ({madre}) → {numero}")
