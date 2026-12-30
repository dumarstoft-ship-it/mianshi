#!/usr/bin/env python3
"""广东文旅 B 端普查快照复验。只读。运行时不联网。
默认只依赖 Python 3.9+ 标准库。传入 --pages 时另需 PyMuPDF（生成时为 1.26.5）。
原工作包的验收工具另行保留。此处只核快照一致性，不能判断资料真伪或调研质量。
"""
import argparse, csv, hashlib, json, re
from pathlib import Path
from collections import Counter
from datetime import date
D=Path(__file__).resolve().parent
P=D.parent.parent
C=P/'共用'
def check(ok, key):
    if not ok:
        raise SystemExit('未通过　'+str(key))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def lines(file):
    return file.read_text(encoding='utf-8-sig').splitlines()
def load(name,key='编号'):
    rows=[json.loads(u)for u in lines(D/(name+'.jsonl')) if u.strip()]
    d={r[key]:r for r in rows}
    check(len(rows)==len(d),name+'有重复编号')
    return d
def grid(p):
    return list(csv.DictReader(lines(p),delimiter='\t'))
def dates(r,v):
    a=r['比较日期'];b=v['题本日期']
    if r['性质']=='日期待核':return
    check(len(a) in (4,7,10) and not b.startswith(a),[a,b])
    check(date.fromisoformat(a+'-01'*((10-len(a))//3))<=date(2026,12,30),a)
    check(r['性质']==('考前相似' if a<b else '考后延伸'),[a,b,r['来源']])
def audit():
    n=0
    for l in lines(D/'校验.sha256'):
        h,path=l.split('  ',1);target=(P/path).resolve()
        check(P in target.parents and target.is_file() and h==sha(target),path)
        n+=1
    print('文件摘要一致',n)
    meta=json.loads((D/'批次.json').read_text(encoding='utf-8'))
    check(meta['题号摘要']==sha(C/'共同题号.txt') and meta['原件摘要']==sha(C/'广东省考历年面试真题题本.pdf'),'题本或题号摘要')
    q=load('筛题','题号');s=load('来源');t=load('任务')
    check([len(q),len(s),len(t)]==[786,508,47],'表长')
    source=[z for z in lines(C/'共同题号.txt')if z.strip()and not z.startswith('#')]
    check(source==[k+'\t'+x['位置'] for k,x in q.items()],'题号、顺序或位置')
    check(set(t)=={c+str(i).zfill(2)for c,a,b in [('S',0,16),('G',1,22),('X',1,11)]for i in range(a,b)},'任务清单')
    for k,x in t.items():
        check(x['状态']=='有材料' and x['路径'] and x['来源'] and all(z in s for z in x['来源']) and any(s[z]['获取']=='原文' for z in x['来源']),k)
    for k,x in s.items():
        check(x['来源关联'] and set(x['来源关联'])=={i for i,v in t.items() if k in v['来源']},k)
    check(len(set(x['定位'].split('#')[0]for x in s.values()))==len(s),'重复定位')
    seen=Counter()
    for k,x in q.items():
        check(x['主版本'] in q and x['题本'] in s and set(x['异本']+x['线索'])<=s.keys(),k)
        check(x['判定']=='排除' or any(s[r]['获取']=='原文' for r in x['线索']),k)
        check(x['线索']==[r['来源']for r in x['现实对应']],k)
        check(x['判定']!='直接' or any(r['性质']=='考前相似' for r in x['现实对应']),k)
        if x['主版本']!=k:
            a=q[x['主版本']]
            check(a['判定']==x['判定'] and a['线索']==x['线索'],k+'重复标记')
        for r in x['现实对应']:
            dates(r,x);seen[r['性质']]+=1
    check(seen=={'考前相似':298,'考后延伸':416,'日期待核':27},seen)
    print('逐问',dict(Counter(x['判定'] for x in q.values())))
    print('来源',dict(Counter(x['获取'] for x in s.values())))
    print('任务',len(t),'题目及现实材料的关联',dict(seen))
    j=0
    for row in grid(C/'分批.tsv'):
        m=int(row['行数']);cur=list(q)[j:j+m];j+=m
        check([cur[0],cur[m//2],cur[-1]]==[row['起'],row['中间抽样'],row['止']],row['批号'])
    check(j==len(q),'批次行数')
    raw=(D/'检索.html').read_text(encoding='utf-8')
    d=json.loads(raw.split('<script id="dataset" type="application/json">',1)[1].split('</script>',1)[0])
    for k,ref in [('Q',q),('T',t),('R',s)]:
        check(d[k]==list(ref.values()),'检索页数据 '+k)
    print('题号、双向引用、时间标签、分批及离线页数据均一致。')
    return q
def pages(q):
    try:import fitz
    except ImportError:raise SystemExit('未运行页行复算。此项需要本地 PyMuPDF，默认核验不依赖此库。')
    def clean(ls):
        return re.sub(r'\s+','',''.join(y for y in ls if not re.search(r'第\s*\d+\s*页.*共\s*266\s*页',y)))
    with fitz.open(C/'广东省考历年面试真题题本.pdf') as doc:
        p={i+1:page.get_text().splitlines()for i,page in enumerate(doc)}
    check(len(p)==266,'原题本页数')
    with (C/'题套索引.csv').open(encoding='utf-8-sig') as f:
        sets=list(csv.DictReader(f))
    coverage=[];parents=[]
    for b in sets:
        a,z=int(b['起始PDF页']),int(b['结束PDF页']);nums=list(range(a,z+1))
        body=clean(l for u in nums for l in p[u])
        check(re.sub(r'\s','',b['题本日期标题']) in body,b['编号'])
        ids=[int(n)for n in re.findall('第([1-9])题[:：]',body)]
        check(ids==list(range(1,1+int(b['编号题数量']))),b['编号'])
        coverage+=nums;parents+=[b['编号']+'-Q'+str(n)for n in ids]
    check(coverage==list(range(9,267)) and len(parents)==742 and set(parents)==set(x['原编号'] for x in q.values()),'原编号及覆盖范围')
    h={row['题号']:row['原问摘要'] for row in grid(D/'页行摘要.tsv')}
    check(list(q)==list(h),'页行索引顺序')
    for k,x in q.items():
        a,i,b,j=re.match(r'PDF p(\d+)行(\d+)–(?:p(\d+)行)?(\d+)',x['位置']).groups()
        a,i,b,j=map(int,[a,i,b or a,j])
        text=clean(l for y in range(a,b+1) for l in p[y][i-1 if y==a else 0:j if y==b else None])
        check(hashlib.sha256(text.encode()).hexdigest()==h[k]==h[x['主版本']] and text.startswith(x['原问短摘'].rstrip('…')),k+'页行文本，注意核对PyMuPDF版本')
    print('原题页行与短摘一致。224套、742个原编号、786个核对单位。')
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pages',action='store_true',help='按原页行重算问句摘要')
    a=parser.parse_args();q=audit()
    if a.pages:pages(q)
    print('一致性核验结束。原始出处提示另见 复核.md 和 验收/核对.py。')
