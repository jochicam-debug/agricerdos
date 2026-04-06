# Usamos Python base
FROM python:3.11-slim-bullseye

# Instalamos dependencias del sistema
RUN apt-get update && apt-get install -y \
    wkhtmltopdf \
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Carpeta de trabajo
WORKDIR /app

# Instalamos dependencias Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiamos el resto del proyecto
COPY . .

# Exponemos el puerto
EXPOSE 5000

# Servidor de producción
CMD ["waitress-serve", "--host=0.0.0.0", "--port=5000", "app:app"]