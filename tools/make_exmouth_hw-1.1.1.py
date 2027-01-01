"""Predict Exmouth high-water times for one year. Version 1.1.1

Usage: python make_exmouth_hw-1.1.1.py Consolidated_Exmouth_Marina_Tides_Dataset.csv

Least-squares harmonic fit (26 constituents, lunar nodal corrections) to the last
three years of quality-flag-1 Marina readings, Dec 2023 to Nov 2026.
Needs numpy, pandas and scipy. Times are UTC. Estimates only, not for navigation.
"""
import sys, calendar, datetime as dt
import numpy as np, pandas as pd

d=pd.read_csv(sys.argv[1])
T=lambda s:(pd.to_datetime(s,utc=True,format='mixed')-pd.Timestamp('2000-01-01 12:00',tz='UTC')).dt.total_seconds().to_numpy()/3600
mt=T(d.timestamp_utc); mv=pd.to_numeric(d.tide_od_m,errors='coerce').to_numpy().astype(float)
mv[(d.quality_flag!=1)|(np.abs(mv)>20)]=np.nan
def Y(y,m=1): return (calendar.timegm((y,m,1,0,0,0))-calendar.timegm((2000,1,1,12,0,0)))/3600
S8={'M2':28.9841042,'S2':30.0,'N2':28.4397295,'K2':30.0821373,'K1':15.0410686,'O1':13.9430356,'P1':14.9589314,'Q1':13.3986609}
EXT=dict(S8,MU2=27.9682084,NU2=28.5125831,L2=29.5284789,**{'2N2':27.8953548},T2=29.9589333,M4=57.9682084,MS4=58.9841042,MN4=57.4238337,M6=86.9523127,**{'2MS6':87.9682084},M3=43.4761563,MK3=44.0251729,**{'2MK3':42.9271398},SA=0.0410686,SSA=0.0821373,MM=0.5443747,MF=1.0980331,MSF=1.0158958)
def nodal(name,t):
    N=np.radians(125.04452-1934.136261*(t/876600.0)); c,s=np.cos(N),np.sin(N)
    fm,um=1-0.037*c,-2.1*s
    table={'M2':(fm,um),'N2':(fm,um),'MU2':(fm,um),'NU2':(fm,um),'2N2':(fm,um),'L2':(fm,um),'MS4':(fm,um),'2MS6':(fm**2,2*um),
     'M4':(fm**2,2*um),'MN4':(fm**2,2*um),'M6':(fm**3,3*um),'K2':(1.024+0.286*c,-17.7*s),'K1':(1.006+0.115*c,-8.9*s),
     'O1':(1.009+0.187*c,10.8*s),'Q1':(1.009+0.187*c,10.8*s),'MF':(1.043+0.414*c,-23.7*s),'MM':(1-0.13*c,0*s),'MK3':(fm*(1.006+0.115*c),um-8.9*s),
     '2MK3':(fm**2*(1.006+0.115*c),2*um+8.9*s),'M3':(fm**1.5,1.5*um)}
    f,u=table.get(name,(np.ones_like(t),np.zeros_like(t))); return f,np.radians(u)
def X(t,cons,nd):
    cols=[np.ones_like(t)]
    for n,sp in cons.items():
        ph=np.radians(sp)*t; f,u=nodal(n,t) if nd else (1,0)
        cols+= [f*np.cos(ph+u), f*np.sin(ph+u)]
    return np.column_stack(cols)
def fit(t,v,a,b,cons,nd):
    m=(t>=a)&(t<b)&np.isfinite(v)
    A=X(t[m],cons,nd); return np.linalg.solve(A.T@A,A.T@v[m])
def peaks(c,cons,nd,a,b):
    from scipy.signal import find_peaks
    g=np.arange(a-12,b+12,1/12); y=X(g,cons,nd)@c
    i,_=find_peaks(y,distance=96,prominence=0.3)
    A,B,C=y[i-1],y[i],y[i+1]; return g[i]+np.clip(0.5*(A-C)/(A-2*B+C),-1,1)/12

c=fit(mt,mv,Y(2023,12),Y(2026,12),EXT,True)
p=peaks(c,EXT,True,Y(2026,12),Y(2028))
unix=np.round((p*3600+calendar.timegm((2000,1,1,12,0,0)))/60).astype(int)*60
at=lambda *d:calendar.timegm(d+(0,0,0))
year=[e for e in unix if at(2027,1,1)<=e<at(2028,1,1)]
with open('exmouth_hw_2027-1.0.0.csv','w') as f:
    f.write('predicted_hw_utc\n')
    for e in year:
        f.write(dt.datetime.fromtimestamp(int(e),dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')+'\n')
# The module starts in late December 2026, so observed tides can be matched on 1 January
mins=[(int(e)-at(2027,1,1))//60 for e in unix if at(2026,12,20)<=e<at(2028,1,1)]
with open('hw_table.py','w') as f:
    f.write("# Predicted Exmouth high waters, 20 December 2026 to 31 December 2027. Version 1.3.0\n"
            "# Copy this file into the lib folder on the Presto.\n"
            "# Made by tools/make_exmouth_hw-1.1.1.py: harmonic fit to Exmouth Marina readings\n"
            "# Data courtesy of the Southwest Regional Coastal Monitoring Programme,\n"
            "# (c) Teignbridge District Council. Open Government Licence:\n"
            "# https://coastalmonitoring.org/CCO_OGL.pdf\n"
            "# Unofficial estimates. Not for navigation. Times are minutes from 00:00 UTC on 1 January 2027.\n"
            "BASE_DATE = (2027, 1, 1)\nMINUTES = (\n")
    for i in range(0,len(mins),10):
        f.write("    "+", ".join(str(m) for m in mins[i:i+10])+",\n")
    f.write(")\n")
print('Wrote',len(year),'high waters in 2027 and',len(mins),'in hw_table.py')
