# Сравнение скорости и точности расчётов в PostgreSQL и Python.
"""Сравнение расчёта дрейфа в PostgreSQL и Python (раздел 3.5)."""

import csv
import ctypes
import io
import json
import os
import platform
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
import pandas as pd
import psycopg
from scipy.special import ndtr

from app.database import get_connection
from experiments.generate_data import (
    MOSCOW_TZ, SAMPLE_SIZE, SCENARIOS, START_DATE, generate_orders, insert_orders,
)


# Размеры выборок, число повторов и параметры воспроизводимости
SIZES = (10_000, 100_000, 1_000_000)
REPEATS = 10
CALIBRATION_RUNS = 200
CALIBRATION_SEED = 3501
BENCHMARK_SEED = 3502
TOLERANCE = 1e-8
RESULTS = Path(__file__).resolve().parents[1] / 'results'
BENCHMARK_START = datetime(2031, 1, 1, tzinfo=MOSCOW_TZ)


# Загружает эталоны с границами групп и контрольными частотами
def load_baselines(cur):
    cur.execute("""
        SELECT b.baseline_id, b.feature_id, f.value_column, b.ref_n,
               b.cut_points, b.start_at, b.end_at, p.alpha,
               p.psi_limit, p.jsd_limit
        FROM public.baseline b
        JOIN public.feature f USING (feature_id)
        JOIN public.profile p USING (baseline_id)
        WHERE p.calibration_id = 'calibration_10000_v1' AND p.window_n = 10000
        ORDER BY f.value_column
    """)
    baselines = []
    for row in cur.fetchall():
        keys = ('id', 'feature_id', 'feature', 'ref_n', 'cuts', 'start', 'end',
                'alpha', 'psi_limit', 'jsd_limit')
        baseline = dict(zip(keys, row))
        cur.execute("""
            SELECT bin_key, ref_count FROM public.baseline_bin
            WHERE baseline_id = %s
        """, (baseline['id'],))
        baseline['counts'] = dict(cur.fetchall())
        if sum(baseline['counts'].values()) != baseline['ref_n']:
            raise RuntimeError('Некорректный эталон')
        baselines.append(baseline)
    if [b['feature'] for b in baselines] != ['amount', 'channel']:
        raise RuntimeError('Требуются два исходных профиля калибровки')
    return baselines


# Подсчитывает частоты числовых групп с отдельным учётом пропусков.
def numeric_counts(values, cuts, constant=False):
    valid = values[~np.isnan(values)]
    if constant:
        point = cuts[0]
        counts = {'LT': int(np.count_nonzero(valid < point)),
                  'EQ': int(np.count_nonzero(valid == point)),
                  'GT': int(np.count_nonzero(valid > point))}
    else:
        groups = np.searchsorted(cuts, valid, side='right')
        counts = {f'I:{i + 1}': int(n) for i, n in enumerate(
            np.bincount(groups, minlength=len(cuts) + 1))}
    counts['M'] = len(values) - len(valid)
    return counts


def category_counts(values):
    return {('M' if pd.isna(value) else 'C:' + value): int(count)
            for value, count in values.value_counts(dropna=False).items()}


# Вычисляет PSI и JSD по частотам двух распределений.
def metrics(reference, current, alpha):
    keys = sorted(key for key in reference.keys() | current.keys()
                  if reference.get(key, 0) or current.get(key, 0))
    ref = np.array([reference.get(key, 0) for key in keys], dtype=float)
    cur = np.array([current.get(key, 0) for key in keys], dtype=float)
    # Для пустой выборки метрики не определены.
    if not ref.sum() or not cur.sum():
        return None, None
    p = ref / ref.sum()
    q = cur / cur.sum()
    ps = (ref + alpha) / (ref.sum() + len(keys) * alpha)
    qs = (cur + alpha) / (cur.sum() + len(keys) * alpha)
    psi = np.sum((qs - ps) * np.log(qs / ps))
    m = (p + q) / 2
    positive_p = p > 0
    positive_q = q > 0
    jsd = 0.5 * (np.sum(p[positive_p] * np.log(p[positive_p] / m[positive_p]))
                 + np.sum(q[positive_q] * np.log(q[positive_q] / m[positive_q])))
    return float(psi), float(jsd)


# Определяет вероятности групп по параметрам генератора без дрейфа
def calibration_probabilities(baseline):
    """Точные вероятности групп модели generate_data до внесения дрейфа."""
    scenario = SCENARIOS[0]
    if baseline['feature'] == 'channel':
        return dict(zip(('C:' + c for c in scenario['channels']), scenario['probabilities']))
    cuts = np.asarray(baseline['cuts'])
    if 'EQ' in baseline['counts']:
        point = cuts[0]
        bounds = np.array([point - 0.005, point + 0.005])
        cdf = ndtr((np.log(bounds) - 7.5) / 0.6)
        keys = ('LT', 'EQ', 'GT')
    else:
        cdf = ndtr((np.log(cuts - 0.005) - 7.5) / 0.6)
        keys = [f'I:{i + 1}' for i in range(len(cuts) + 1)]
    missing = scenario['missing_rate']
    probabilities = dict(zip(keys, np.diff(np.r_[0, cdf, 1]) * (1 - missing)))
    probabilities['M'] = missing
    return probabilities


# Подбирает пороги для каждого размера окна и признака
def make_thresholds(baselines):
    rng = np.random.default_rng(CALIBRATION_SEED)
    thresholds = {}
    records = []
    for n in SIZES:
        for baseline in baselines:
            if n == SAMPLE_SIZE:
                limits = baseline['psi_limit'], baseline['jsd_limit']
                method = 'calibration_10000_v1'
                seed = 2026
            else:
                probabilities = calibration_probabilities(baseline)
                samples = rng.multinomial(n, list(probabilities.values()), size=CALIBRATION_RUNS)
                results = [metrics(baseline['counts'], dict(zip(probabilities, counts)),
                                   baseline['alpha']) for counts in samples]
                limits = tuple(np.quantile(results, 0.95, axis=0, method='inverted_cdf'))
                method = 'independent_multinomial_counts'
                seed = CALIBRATION_SEED
            thresholds[n, baseline['feature']] = limits
            records.append(dict(window_n=n, feature=baseline['feature'],
                                baseline_id=baseline['id'], alpha=baseline['alpha'],
                                psi_limit=limits[0], jsd_limit=limits[1],
                                calibration_runs=CALIBRATION_RUNS, seed=seed, method=method))
    return thresholds, records


# Выгружает результат запроса (CSV)
def copy_csv(cur, query, params):
    """Одинаковый формат передачи для обеих реализаций, включая заголовок."""
    payload = io.BytesIO()
    with cur.copy('COPY (' + query + ") TO STDOUT WITH (FORMAT CSV, HEADER, NULL '\\N')", params) as copy:
        # Собираем блоки потока в общий буфер.
        for block in copy:
            payload.write(block)
    return payload


# Читает суммы заказов и каналы продаж за заданный период
def read_orders(cur, start, end):
    payload = copy_csv(cur, """
        SELECT amount::double precision AS amount, channel FROM public.orders
        WHERE created_at >= %s AND created_at < %s
    """, (start, end))
    size = payload.tell()
    payload.seek(0)
    data = pd.read_csv(payload, dtype={'amount': float, 'channel': 'string'},
                       keep_default_na=False, na_values=['\\N'])
    return data, size


# Рассчитывает метрики и решения средствами Python.
def python_check(cur, start, end, n, baselines, thresholds):
    data, size = read_orders(cur, start, end)
    result = []
    for baseline in baselines:
        feature = baseline['feature']
        if feature == 'amount':
            counts = numeric_counts(data.amount.to_numpy(), baseline['cuts'], 'EQ' in baseline['counts'])
        else:
            counts = category_counts(data.channel)
        actual = sum(counts.values())
        psi, jsd = metrics(baseline['counts'], counts, baseline['alpha'])
        psi_limit, jsd_limit = thresholds[n, feature]
        status = 'insufficient_data' if actual == 0 else ('completed' if actual == n else 'size_mismatch')
        result.append(dict(feature=feature, actual_n=actual, psi=psi, jsd=jsd, status=status,
                           psi_flag=psi > psi_limit if status == 'completed' else None,
                           jsd_flag=jsd > jsd_limit if status == 'completed' else None))
    return result, size


# Получает метрики и решения по порогам из PostgreSQL
def sql_check(cur, start, end, n, baselines, thresholds):
    params = []
    for baseline in baselines:
        params.extend((baseline['id'], baseline['alpha'], *thresholds[n, baseline['feature']]))
    params.extend((start, end, n))
    payload = copy_csv(cur, """
        WITH settings(baseline_id, alpha, psi_limit, jsd_limit) AS (
            VALUES (%s::bigint, %s::double precision, %s::double precision, %s::double precision),
                   (%s::bigint, %s::double precision, %s::double precision, %s::double precision)
        ), window_args AS (
            SELECT %s::timestamptz AS start_at, %s::timestamptz AS end_at, %s::bigint AS n
        )
        SELECT m.feature_name AS feature, m.current_size AS actual_n, m.psi, m.jsd,
               CASE WHEN m.current_size = 0 THEN 'insufficient_data'
                    WHEN m.current_size <> w.n THEN 'size_mismatch' ELSE 'completed' END AS status,
               CASE WHEN m.current_size = w.n THEN m.psi > s.psi_limit END AS psi_flag,
               CASE WHEN m.current_size = w.n THEN m.jsd > s.jsd_limit END AS jsd_flag
        FROM settings s CROSS JOIN window_args w
        CROSS JOIN LATERAL public.calculate_drift_metrics(s.baseline_id, w.start_at, w.end_at, s.alpha) m
        ORDER BY m.feature_name
    """, params)
    size = payload.tell()
    rows = csv.DictReader(io.StringIO(payload.getvalue().decode('utf-8')))
    result = []
    for row in rows:
        result.append(dict(feature=row['feature'], actual_n=int(row['actual_n']),
                           psi=None if row['psi'] == '\\N' else float(row['psi']),
                           jsd=None if row['jsd'] == '\\N' else float(row['jsd']), status=row['status'],
                           psi_flag=None if row['psi_flag'] == '\\N' else row['psi_flag'] == 't',
                           jsd_flag=None if row['jsd_flag'] == '\\N' else row['jsd_flag'] == 't'))
    return result, size


# Сверяет решения и численные результаты двух реализаций
def compare(sql, python, n, thresholds, label):
    if len(sql) != len(python):
        raise AssertionError('Разное число признаков')
    records = []
    for left, right in zip(sql, python):
        psi_limit, jsd_limit = thresholds[n, left['feature']]
        record = dict(window_n=n, window=label, feature=left['feature'],
                      psi_limit=psi_limit, jsd_limit=jsd_limit)
        for key in ('feature', 'actual_n', 'status', 'psi_flag', 'jsd_flag'):
            if left[key] != right[key]:
                limits = thresholds[n, left['feature']]
                raise AssertionError(f'Расхождение {key}: {left}, {right}; пороги {limits}')
        for name in ('psi', 'jsd'):
            a, b = left[name], right[name]
            error = abs(a - b) if a is not None and b is not None else (0 if a == b else float('inf'))
            if not np.isfinite(error) or error > TOLERANCE:
                raise AssertionError(f'Расхождение {name}: {a}, {b}')
            record.update({f'sql_{name}': a, f'python_{name}': b, f'{name}_abs_diff': error})
        record.update(actual_n=left['actual_n'], status=left['status'],
                      psi_flag=left['psi_flag'], jsd_flag=left['jsd_flag'])
        records.append(record)
    return records


# Измеряет длительность вызова и возвращает результат проверки
def timed_check(function, *args):
    started = perf_counter()
    result, payload = function(*args)
    return result, payload, (perf_counter() - started) * 1000


# Готовит временные интервалы с заданным числом заказов
def prepare_windows(cur):
    cur.execute('SELECT count(*) FROM public.orders WHERE created_at >= %s AND created_at < %s',
                (BENCHMARK_START, BENCHMARK_START + timedelta(days=len(SIZES))))
    if cur.fetchone()[0]:
        raise RuntimeError('Период эксперимента уже занят')
    rng = np.random.default_rng(BENCHMARK_SEED)
    windows = {}
    for i, n in enumerate(SIZES):
        start = BENCHMARK_START + timedelta(days=i)
        scenario = SCENARIOS[0].copy()
        scenario.update(day=(start - START_DATE).days, amount_factor=1.05,
                        probabilities=[0.50, 0.40, 0.10])
        for _ in range(n // SAMPLE_SIZE):
            insert_orders(cur, generate_orders(scenario, rng))
        windows[n] = (start, start + timedelta(days=1))
        print(f'Prepared {n:,} rows', flush=True)
    return windows


# Строит числовой и категориальный эталоны
def build_python_baselines(cur, start, end):
    data, _ = read_orders(cur, start, end)
    values = data.amount.to_numpy()
    valid = values[~np.isnan(values)]
    low, high = valid.min(), valid.max()
    constant = low == high
    if constant:
        cuts = np.array([low])
    else:
        cuts = np.unique(np.quantile(valid, np.arange(1, 10) / 10, method='inverted_cdf'))
        cuts = cuts[cuts > low]
        if not len(cuts):
            cuts = np.array([high])
    return cuts.tolist(), numeric_counts(values, cuts, constant), category_counts(data.channel)


# Сравнивает время построения эталонов в SQL и Python
def measure_baselines(cur, baselines):
    start, end = baselines[0]['start'], baselines[0]['end']
    if any((b['start'], b['end']) != (start, end) for b in baselines):
        raise RuntimeError('Эталоны используют разные периоды')
    records = []
    for repeat in range(REPEATS + 1):
        order = ('sql', 'python') if repeat % 2 else ('python', 'sql')
        for method in order:
            if method == 'sql':
                cur.execute('SAVEPOINT baseline_measurement')
                started = perf_counter()
                for baseline in baselines:
                    cur.execute('SELECT public.create_baseline(%s, %s, %s)',
                                (baseline['feature_id'], start, end))
                    cur.fetchone()
                elapsed = (perf_counter() - started) * 1000
                cur.execute('ROLLBACK TO SAVEPOINT baseline_measurement')
                cur.execute('RELEASE SAVEPOINT baseline_measurement')
            else:
                started = perf_counter()
                cuts, numeric, categorical = build_python_baselines(cur, start, end)
                elapsed = (perf_counter() - started) * 1000
                if cuts != baselines[0]['cuts'] or any(
                    {k: v for k, v in counts.items() if v} != {k: v for k, v in b['counts'].items() if v}
                    for counts, b in zip((numeric, categorical), baselines)
                ):
                    raise AssertionError('Python не воспроизвёл готовый эталон')
            if repeat:
                records.append(dict(repeat=repeat, method=method, reference_n=baselines[0]['ref_n'],
                                    elapsed_ms=elapsed))
    return records


# Собирает параметры
def environment_info(cur):
    cur.execute('SELECT version(), inet_server_addr()::text, inet_client_addr()::text')
    version, server, client = cur.fetchone()
    cur.execute("SELECT name, setting, unit FROM pg_settings WHERE name IN "
                "('shared_buffers', 'work_mem', 'max_parallel_workers_per_gather', 'jit') ORDER BY name")
    db_settings = cur.fetchall()
    cpu = platform.processor()
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
                cpu = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
        except OSError:
            pass
        memory = (ctypes.c_ulonglong * 8)()
        memory[0] = ctypes.sizeof(memory)
        ram = round(memory[1] / 2**30, 2) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) else None
    else:
        ram = round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**30, 2)
    return dict(timestamp=datetime.now(MOSCOW_TZ).isoformat(), os=platform.platform(), cpu=cpu,
                logical_processors=os.cpu_count(), ram_gib=ram, postgres=version,
                server_address=server, client_address=client, python=platform.python_version(),
                numpy=np.__version__, pandas=pd.__version__, psycopg=psycopg.__version__,
                postgres_settings=db_settings, repeats=REPEATS, warmup_runs=1,
                calibration_seed=CALIBRATION_SEED, benchmark_seed=BENCHMARK_SEED,
                tolerance=TOLERANCE, payload_format='PostgreSQL COPY CSV UTF-8, HEADER, NULL \\N',
                scenario=dict(amount_factor=1.05, channel_probabilities=[0.5, 0.4, 0.1], missing_rate=0.02))


# Записывает результаты измерений в файл CSV
def save_csv(name, records):
    pd.DataFrame(records).to_csv(RESULTS / name, index=False, encoding='utf-8-sig')


# Запускает сравнение реализаций и сохраняет результаты
def main():
    timings, comparisons = [], []
    with get_connection() as conn:
        conn.autocommit = True
        with conn.transaction(force_rollback=True):
            with conn.cursor() as cur:
                cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                environment = environment_info(cur)
                baselines = load_baselines(cur)
                thresholds, threshold_records = make_thresholds(baselines)
                baseline_timings = measure_baselines(cur, baselines)
                for day in range(1, 9):
                    start = START_DATE + timedelta(days=day)
                    end = start + timedelta(days=1)
                    args = (cur, start, end, SAMPLE_SIZE, baselines, thresholds)
                    sql, _ = sql_check(*args)
                    python, _ = python_check(*args)
                    comparisons.extend(compare(sql, python, SAMPLE_SIZE, thresholds, f'existing_day_{day}'))
                args = (cur, START_DATE + timedelta(days=1), START_DATE + timedelta(days=2),
                        100_000, baselines, thresholds)
                sql, _ = sql_check(*args)
                python, _ = python_check(*args)
                comparisons.extend(compare(sql, python, 100_000, thresholds, 'existing_size_mismatch'))
                windows = prepare_windows(cur)
                cur.execute('ANALYZE public.orders')
                for n, (start, end) in windows.items():
                    args = (cur, start, end, n, baselines, thresholds)
                    for repeat in range(REPEATS + 1):
                        order = ('sql', 'python') if repeat % 2 else ('python', 'sql')
                        outputs = {}
                        for method in order:
                            function = sql_check if method == 'sql' else python_check
                            result, payload, elapsed = timed_check(function, *args)
                            if any(row['actual_n'] != n or row['status'] != 'completed' for row in result):
                                raise AssertionError('Неверный размер экспериментального окна')
                            outputs[method] = result
                            if repeat:
                                timings.append(dict(window_n=n, repeat=repeat, method=method,
                                                    order_in_pair=order.index(method) + 1,
                                                    elapsed_ms=elapsed, payload_bytes=payload))
                        comparisons.extend(compare(outputs['sql'], outputs['python'], n, thresholds,
                                                   f'benchmark_repeat_{repeat}'))
                        if repeat:
                            print(f'{n:,}: {repeat}/{REPEATS}', flush=True)
        with conn.cursor() as cur:
            cur.execute('SELECT count(*) FROM public.orders WHERE created_at >= %s AND created_at < %s',
                        (BENCHMARK_START, BENCHMARK_START + timedelta(days=len(SIZES))))
            if cur.fetchone()[0]:
                raise AssertionError('Экспериментальные записи остались в БД')
            cur.execute('ANALYZE public.orders')

    summary = []
    for n in SIZES:
        sql = [r for r in timings if r['window_n'] == n and r['method'] == 'sql']
        python = [r for r in timings if r['window_n'] == n and r['method'] == 'python']
        sql_ms = median(r['elapsed_ms'] for r in sql)
        python_ms = median(r['elapsed_ms'] for r in python)
        sql_bytes = median(r['payload_bytes'] for r in sql)
        python_bytes = median(r['payload_bytes'] for r in python)
        summary.append(dict(window_n=n, sql_median_ms=sql_ms, python_median_ms=python_ms,
                            python_to_sql_time=python_ms / sql_ms, sql_payload_bytes=sql_bytes,
                            python_payload_bytes=python_bytes, python_to_sql_payload=python_bytes / sql_bytes))
    save_csv('benchmark_timings.csv', timings)
    save_csv('benchmark_summary.csv', summary)
    save_csv('benchmark_comparison.csv', comparisons)
    save_csv('benchmark_thresholds.csv', threshold_records)
    save_csv('benchmark_baseline_timings.csv', baseline_timings)
    (RESULTS / 'benchmark_environment.json').write_text(json.dumps(environment, ensure_ascii=False, indent=2),
                                                       encoding='utf-8')
    print(pd.DataFrame(summary).to_string(index=False), flush=True)
    print('Benchmark complete. Temporary data rolled back.', flush=True)

if __name__ == '__main__':
    main()
