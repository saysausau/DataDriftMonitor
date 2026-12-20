# Проверка частоты обнаружения дрейфа при разных размерах выборки
"""Run from project root: python -m experiments.validation"""
from experiments.benchmark import RESULTS, SCENARIOS, get_connection, load_baselines, metrics, numeric_counts
import numpy as np
import pandas as pd
import json

# Оценивает срабатывания PSI и JSD в повторных испытаниях
def main():
    limits = pd.read_csv(RESULTS/'benchmark_thresholds.csv', float_precision='round_trip').set_index(['window_n','feature'])
    with get_connection() as conn:
        conn.execute('SET TRANSACTION READ ONLY')
        baselines = load_baselines(conn.cursor())
    records = []
    seed = np.random.SeedSequence(3503)
    for n in (10000,100000,1000000):
        for s in SCENARIOS[1:]:
            for trial, child in enumerate(seed.spawn(100),1):
                rng = np.random.default_rng(child)
                values = np.round(rng.lognormal(7.5,0.6,n)*s['amount_factor'],2)
                values[rng.random(n)<s['missing_rate']] = np.nan
                cats = rng.multinomial(n,s['probabilities'])
                counts = [numeric_counts(values,baselines[0]['cuts']),
                          dict(zip(['C:'+k for k in s['channels']],map(int,cats)))]
                for b,c in zip(baselines,counts):
                    f=b['feature']
                    t=limits.loc[n,f]
                    assert sum(c.values())==n and t.baseline_id==b['id'] and t.alpha==b['alpha']
                    if n==10000:
                        assert t.psi_limit==b['psi_limit'] and t.jsd_limit==b['jsd_limit']
                    psi,jsd=metrics(b['counts'],c,t.alpha)
                    p,j=bool(psi>t.psi_limit),bool(jsd>t.jsd_limit)
                    changed=s['day'] in ([2,3,4,6] if f=='amount' else [5,7])
                    records.append([n,s['day'],trial,child.spawn_key[0],f,changed,psi,jsd,p,j,p or j,json.dumps(c)])
            print(n,s['day'],flush=True)
    df=pd.DataFrame(records,columns='n scenario trial stream feature changed psi jsd psi_flag jsd_flag alarm counts'.split())
    assert len(df)==4200 and not df.isna().any().any()
    df.to_csv(RESULTS/'validation_trials.csv',index=False)
    summary=df.groupby(['n','scenario','feature','changed'])[['psi_flag','jsd_flag','alarm']].sum()
    summary.to_csv(RESULTS/'validation_summary.csv')
    print(summary)

if __name__=='__main__':
    main()
