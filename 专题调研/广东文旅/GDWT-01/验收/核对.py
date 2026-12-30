#!/usr/bin/env python3
"""离线检查 GDWT-01 的交接材料。只读，不会联网或修改任何回传文件。"""
import argparse
import json
import re
from pathlib import Path
from collections import Counter

SCOPE = {"S%02d"%i for i in range(16)} | {"G%02d"%i for i in range(1,22)}
problems = []
warnings = []
def bad(s):
    problems.append(s)
def warn(s):
    warnings.append(s)
def short(ids):
    v = sorted(ids)
    return "、".join(v[:25]) + (" 等共 %d 项"%len(v) if len(v)>25 else "")
def lines(f):
    try:
        return [(n,t.strip()) for n,t in enumerate(f.read_text(encoding="utf-8-sig").splitlines(),1) if t.strip()]
    except (OSError,UnicodeError):
        bad(str(f)+" 不存在或不能按 UTF-8 读取")
        return []
def keys(f, deep=False):
    d=set()
    for n,t in lines(f):
        if t.startswith("#"): continue
        a=t.split("\t")
        k=a[0].strip()
        if deep and (not re.fullmatch("D[0-9]+",k) or len(a)<2 or not a[1].strip()):
            bad("%s 第%d行应为 D编号、制表符和核验问题"%(f.name,n))
        if k in d: bad(f.name+" 编号重复 "+k)
        d.add(k)
    if not d: bad(f.name+" 为空，没有冻结分母")
    return d
def has(r, fields, place):
    for k in fields.split():
        x=r.get(k)
        if not isinstance(x,str) or not x.strip() or re.search(r'<[^>]+>',x) or x.strip() in ("...","待填","TODO"):
            bad(place+" 缺少有效字段 "+k)
            r[k]=""
def read(f, key, fields):
    d={}
    for n,t in lines(f):
        mark="%s/%s 行%d"%(f.parent.name,f.name,n)
        try: r=json.loads(t)
        except ValueError:
            bad(mark+" JSON 格式错误")
            continue
        if not isinstance(r,dict):
            bad(mark+" 需要 JSON 对象")
            continue
        has(r,key+" "+fields,mark)
        k=r.get(key)
        if not k: continue
        if k in d: bad(mark+" 重复主键 "+k)
        d[k]=r
    return d
def arr(r,key,p,items=True):
    a=r.get(key)
    if not isinstance(a,list) or (items and any(not isinstance(t,str) or not t.strip() for t in a)):
        bad(p+" 缺少有效数组 "+key)
        return []
    return a
def enum(r,k,options,p):
    if r.get(k) not in options.split(): bad(p+" "+k+" 不在约定范围")
def run(folder, name, ids, deep):
    p=folder/"回传"/name
    def a(s): return name+" "+s
    try:
        m=json.loads((p/"批次.json").read_text(encoding="utf-8-sig"))
        if not isinstance(m,dict): raise ValueError()
    except (OSError,ValueError):
        bad(a("缺失有效的 批次.json"))
        m={}
    has(m,"端 版本 截止日 输入版 阶段 环境",a("批次"))
    if (m["端"],m["版本"],m["截止日"],m["阶段"])!=(name,"GDWT-01","2026-12-30","深读" if deep is not None else "普查"):
        bad(a("批次的端、版本、截止日或阶段不匹配"))
    tasks=read(p/"任务.jsonl","编号","状态 发现")
    src=read(p/"来源.jsonl","编号","标题 发布者 发布日期 定位 类别 地区 源头 获取 说明")
    qs=read(p/"筛题.jsonl","题号","考试 位置 判定 理由")
    ev=read(p/"证据.jsonl","编号","任务 来源 案例 类别 位置 时地 陈述 边界") if deep is not None else {}
    if not lines(p/"交接.md"): bad(a("没有交接记录"))
    if not src: bad(a("没有实际来源记录"))
    if not qs: bad(a("没有逐题记录"))
    want=SCOPE|(deep or set())
    for kind,delta in [("缺任务",want-tasks.keys()),("漏题",ids-qs.keys()),("题号不在共同清单",qs.keys()-ids)]:
        if delta: bad(a(kind+" "+short(delta)))
    attached=set()
    for k,r in src.items():
        enum(r,"获取","原文 部分 线索 排除",a(k))
        if r["源头"] in ("待核","未知"): warn(a(k+" 需要核实原始出处"))
    for k,r in tasks.items():
        pos=a(k)
        if k not in want and not re.fullmatch("X[0-9]+",k): bad(pos+" 非约定任务编号")
        enum(r,"状态","未查 进行中 有材料 查无 受阻 待核",pos)
        paths=arr(r,"路径",pos)
        refs=set(arr(r,"来源",pos))
        attached.update(refs)
        if not paths: bad(pos+" 无检索路径")
        if refs-src.keys(): bad(pos+" 找不到来源 "+short(refs-src.keys()))
        if r["状态"]=="有材料":
            if not any(src[i]["获取"]=="原文" for i in refs & src.keys()): bad(pos+" 报有材料却无已核原文")
        else:
            has(r,"下一步",pos)
            if r["状态"] in ("未查","进行中"): bad(pos+" 尚未查完")
            else: warn(pos+" "+r["状态"]+" 需要人工决定补查或保留缺口")
    for field in ("路径","来源","发现"):
        buckets={}
        for k,r in tasks.items():
            if r["状态"]!="有材料": continue
            val=json.dumps(r.get(field),ensure_ascii=False,sort_keys=True)
            buckets.setdefault(val,set()).add(k)
        for bids in buckets.values():
            if len(bids)>=4: warn(a(field+" 完全重复，检查是否批量套填 "+short(bids)))
    if src.keys()-attached: warn(a("未关联任务的来源 "+short(src.keys()-attached)))
    for k,r in qs.items():
        enum(r,"判定","直接 迁移 其他题型 排除 待判",a(k))
        if r["判定"]=="待判": warn(a(k+" 需人工判题"))
        refs=set(arr(r,"线索",a(k)))
        if refs-src.keys(): bad(a(k+" 题目线索引用不存在的来源"))
        if r["判定"] in ("直接","迁移") and not refs and not str(r.get("备注") or "").strip():
            warn(a(k+" 尚无现实线索或查找说明"))
    pointed=set()
    for k,r in ev.items():
        pos=a(k)
        enum(r,"类别","要求 执行 观察 解释 反证",pos)
        j=r["任务"]
        if j not in deep or j not in tasks: bad(pos+" 没有对应的共同深读任务")
        elif r["来源"] not in arr(tasks[j],"来源",a(j)): bad(pos+" 未在对应任务登记此来源")
        if r["来源"] not in src or src[r["来源"]]["获取"]!="原文": bad(pos+" 无已核原文")
        pointed.add(j)
        for t in arr(r,"题目",pos,False):
            if not isinstance(t,dict):
                bad(pos+" 题目关联不是对象")
                continue
            has(t,"号 性质 理由",pos)
            if t["号"] not in qs: bad(pos+" 题号未在本端筛题记录中")
            enum(t,"性质","明确出处 考前相似 考后延伸 日期待核",pos)
            if t["性质"]=="明确出处": warn(pos+" 明确出处须人工回查直接证据")
    if deep is not None:
        if not ev: bad(a("没有深读证据"))
        for k in deep-pointed:
            if k in tasks and tasks[k]["状态"]=="有材料": bad(a(k+" 声称有材料却无证据行"))
            else: warn(a(k+" 无深读证据"))
    loc=Counter(r["定位"] for r in src.values() if r["定位"] and r["获取"]=="原文")
    if any(v>1 for v in loc.values()): warn(a("发现重复原文定位，核对版本与同源关系"))
    print(name,"任务状态",dict(Counter(r["状态"] for r in tasks.values())))
    print(name,"逐问",len(ids&qs.keys()),"/",len(ids),"已核原文定位",len(loc),"深读证据",len(ev))
    return m,set(loc),qs,tasks
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root",type=Path,default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--deep",action="store_true")
    ap.add_argument("--only",choices=["A","B"])
    args=ap.parse_args()
    f=args.root
    ids=keys(f/"共用"/"共同题号.txt")
    deep=keys(f/"共用"/"共同深读.tsv",True) if args.deep else None
    versions=[run(f,n,ids,deep) for n in ([args.only] if args.only else ["A","B"])]
    if len(versions)==2:
        (ma,sa,qa,ta),(mb,sb,qb,tb)=versions
        if ma["输入版"]!=mb["输入版"]: bad("两端输入版号不同，请先核对共同输入")
        print("按完整定位字符串初比 A 独有",len(sa-sb),"B 独有",len(sb-sa),"相同",len(sa&sb))
        print("定位不同可能为同源。定位相同也需检查快照版本。数量不表示质量。")
        diff={k for k in qa.keys()&qb.keys() if qa[k]["判定"]!=qb[k]["判定"]}
        if diff: warn("两端判题不同 "+short(diff))
        missing={k for k in SCOPE|(deep or set()) if all(d.get(k,{}).get("状态")!="有材料" for d in [ta,tb])}
        if missing: warn("两边都没有可用材料的共同项 "+short(missing))
    for heading,rows in [("结构问题",problems),("复查提示",warnings)]:
        print(heading,len(rows))
        for x in rows: print(" -",x)
    print("本检查不验证真伪、正文内容、检索充分性、来源独立性及框架好坏。")
    return 2 if problems else 1 if warnings else 0
if __name__=="__main__":
    raise SystemExit(main())
