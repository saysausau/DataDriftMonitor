# DataDriftMonitor

Приложение на Streamlit для отслеживания изменений в суммах заказов и каналах продаж.

## Первый запуск

Нужны Python 3.13 и запущенный PostgreSQL (проект проверялся на версии 19). Откройте PowerShell в папке `DataDriftMonitor`.

1. Установите зависимости и создайте пустую базу данных.

```powershell
# Если PostgreSQL установлен в другой папке, замените путь ниже.
$env:Path = "C:\Program Files\PostgreSQL\19\bin;$env:Path"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
createdb -h localhost -U postgres datadrift
```

2. Создайте рядом с `README.md` файл `.env` и укажите свой пароль PostgreSQL.

```dotenv
DB_HOST=localhost
DB_PORT=5432
DB_NAME=datadrift
DB_USER=postgres
DB_PASSWORD=ваш_пароль
```

3. Подготовьте таблицы, демоданные и профили мониторинга. Выполните блок один раз.

```powershell
function Invoke-ProjectSql($numbers) {
    foreach ($n in $numbers) {
        $file = Get-Item "database/${n}_*.sql"
        psql -h localhost -U postgres -d datadrift -v ON_ERROR_STOP=1 -f $file.FullName
        if ($LASTEXITCODE) { throw $file.Name }
    }
}
$env:PGCLIENTENCODING = "UTF8"
Invoke-ProjectSql '01','02','03'
.\.venv\Scripts\python.exe -m experiments.generate_data
Invoke-ProjectSql '05','06','07','09','12'
.\.venv\Scripts\python.exe -m experiments.calibration
```

## Запуск приложения

```powershell
.\.venv\Scripts\python.exe -m streamlit run app/main.py
```

Откройте [localhost:8501](http://localhost:8501). Для остановки нажмите `Ctrl+C`.

[Сравнение SQL и Python](BENCHMARK.md)
