FROM python:3.12-slim

WORKDIR /app

# Обновляем pip и устанавливаем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Проверка, что uvicorn установлен (помогает при отладке)
RUN python -c "import uvicorn; print('uvicorn', uvicorn.__version__)" || \
    (echo 'ERROR: uvicorn not installed' && exit 1)

# Копируем код
COPY . /app/api

# Запускаем Uvicorn через модуль Python
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
