"""Fail-closed monthly target audit; daily dates must be completed KST dates."""
import argparse, calendar, csv, datetime as dt, json, math
from pathlib import Path

RULES=json.loads((Path(__file__).parent/'config/acceptance.json').read_text())

def audit(path):
    dates={}
    with open(path, newline='', encoding='utf-8-sig') as f:
        reader=csv.DictReader(f)
        if not {'date','return_pct'} <= set(reader.fieldnames or []):
            raise ValueError('date,return_pct required (percent units; completed KST days)')
        for row in reader:
            day=dt.date.fromisoformat(row['date']); r=float(row['return_pct'])
            if day in dates or not math.isfinite(r) or r <= -100: raise ValueError('duplicate or invalid daily return')
            dates[day]=r
    if not dates: raise ValueError('empty evidence')
    ordered=sorted(dates)
    if len(ordered)!=(ordered[-1]-ordered[0]).days+1: raise ValueError('missing daily dates including idle days')
    months={}; equity=peak=100.; mdd=0.
    for day in ordered:
        r=dates[day]; equity*=1+r/100; peak=max(peak,equity); mdd=max(mdd,1-equity/peak)
        m=months.setdefault(day.strftime('%Y-%m'),{'days':0,'hit_days':0,'factor':1.})
        m['days']+=1; m['hit_days']+=r>=RULES['daily_net_return_pct']; m['factor']*=1+r/100
    streak=best=0
    for month,m in months.items():
        year,mon=map(int,month.split('-')); m['complete']=m['days']==calendar.monthrange(year,mon)[1]
        m['return_pct']=100*(m.pop('factor')-1)
        m['target_met']=m['complete'] and m['hit_days']>=RULES['minimum_hit_days_per_complete_month'] and m['return_pct']>0
        streak=streak+1 if m['target_met'] else 0; best=max(best,streak)
    return {'start':str(ordered[0]),'end':str(ordered[-1]),'days':len(dates),'net_return_pct':equity-100,'daily_close_mdd_pct':100*mdd,'hit_days':sum(r>=5 for r in dates.values()),'loss_days':sum(r<0 for r in dates.values()),'worst_day_pct':min(dates.values()),'longest_target_month_streak':best,'numerical_gate':best>=RULES['minimum_consecutive_independent_months'] and all(m['target_met'] for m in months.values() if m['complete']),'months':months}

def main():
    p=argparse.ArgumentParser(); p.add_argument('daily'); p.add_argument('--stress'); a=p.parse_args()
    base=audit(a.daily); stress=audit(a.stress) if a.stress else None
    aligned=bool(stress and (base['start'],base['end'])==(stress['start'],stress['end']))
    numerical=bool(base['numerical_gate'] and aligned and stress['numerical_gate'])
    print(json.dumps({'base':base,'stress':stress,'paired_numerical_gate':numerical,'deployment':'BLOCKED','reason':'Independent provenance, intraday drawdown, actual funding, liquidation and execution checks require separate evidence.'},indent=2))
if __name__=='__main__': main()
