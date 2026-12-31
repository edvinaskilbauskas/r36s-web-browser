#!/usr/bin/env python3
"""A page that its scripts have changed is read on from where the change begins (Page.follow). That has to give
what reading all of it gives: random pages, random changes. python3 tests/test_follow.py [seed] [seconds]
"""
import os
import random
import sys
import time
sys.dont_write_bytecode = True; sys.path.insert(0,os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),"app"))
from page import Field, Link, Page, Style
def attrs(o):
    d={k:v for k,v in vars(o).items() if k not in("form","fields","options")}; d["options"]=getattr(o,"options",None)
    if isinstance(o,Field): d["form"]=(o.form.action,o.form.method,[(f.kind,f.name,f.value,f.default,f.checked,f.jsid) for f in o.form.fields],o in o.form.fields)
    return (type(o).__name__,d)
def flat(p):
    n={id(t):i for i,t in enumerate(p.targets)}
    def one(x):
        if isinstance(x,Style): return (x.size,x.bold,x.kind,n.get(id(x.link)) if x.link else None)
        if isinstance(x,(Link,Field)): return n.get(id(x))
        return x
    return [tuple(one(x) for x in i) for i in p.items],[attrs(t) for t in p.targets],p.styled_html(),p.base,p.refresh
R=random.Random(int(sys.argv[1]) if len(sys.argv)>1 else 1)
W="one two three four &amp; x&lt;y".split()
def text(): return " "*R.randint(0,1)+" ".join(R.choice(W) for _ in range(R.randint(1,4)))+" "*R.randint(0,1)
def el(d=0):
    k=R.random(); inside=lambda n=3:"".join(el(d+1) for _ in range(R.randint(0,n))) if d<4 else text()
    j=R.randint(1,99)
    if k<.25: return text()
    if k<.33: return '<a href="/%d">%s</a>'%(j,inside(1))
    if k<.5: return '<{0} class="c{1}">{2}</{0}>'.format(R.choice(["div","p","section","span","b","h2","blockquote"]),j,inside())
    if k<.56: return "<ul>%s</ul>"%"".join("<li>%s</li>"%inside(2) for _ in range(R.randint(1,3)))
    if k<.6: return "<ol>%s</ol>"%"".join("<li>%s</li>"%text() for _ in range(3))
    if k<.63: return "<table><tr><td>%s</td><th>%s</th></tr></table>"%(text(),inside(1))
    if k<.66: return "<pre>a\n%s</pre>"%text()
    if k<.70: return '<img src="/%d.png" alt="q">'%j
    if k<.73: return "<br>"
    if k<.76: return "<hr>"
    if k<.79: return '<input name="n%d" value="v" data-jsid="%d">'%(j,j)
    if k<.82: return '<form action="/f%d"><input type="hidden" name="h" value="%d"><input name="z"><input type="checkbox" name="c" checked=""><button name="b" data-jsid="%d">%s</button>%s</form>'%(j,j,j,text(),el(3))
    if k<.85: return '<select name="s"><option value="1">a</option><option selected="">%s</option></select>'%text()
    if k<.87: return '<textarea name="t">%s</textarea>'%text()
    if k<.90: return '<div data-jsid="%d" data-jsclick="">%s</div>'%(j,text())
    if k<.92: return '<style>.a{color:red}</style>'
    if k<.93: return '<div style="display:none">%s</div>'%inside()
    if k<.94: return '<img data-src="/z.png">'
    if k<.95: return '<svg><path d="M0"></path></svg>'
    if k<.96: return '<iframe src="http://e.com/x%d"></iframe>'%j
    if k<.97: return '<a id="i%d" name="k"></a>'%j
    if k<.975: return '<canvas data-drawn=""></canvas>'
    return '<div data-jsid="%d" data-jsclick=""><div>%s</div></div>'%(j,text())
end=time.time()+float(sys.argv[2]) if len(sys.argv)>2 else time.time()+8; used=n=0
while time.time()<end:
    parts=[el() for _ in range(R.choice([20,60,150]))]
    make=lambda:"<!DOCTYPE html><html><head><title>T</title></head><body>"+"".join(parts)+"</body></html>"
    def full(h):
        p=Page("http://x.org/a","",js=True); p.feed(h); p.close(); return p
    old=full(make())
    for _ in range(6):
        for t in old.targets:
            if isinstance(t,Field) and R.random()<.3:
                t.sent=True
                if t.kind in('checkbox','radio'): t.checked=not t.checked
                elif t.kind!='submit': t.value='typed'
        for _ in range(R.choice([1,1,1,2])):
            i=R.randrange(len(parts)); w=R.random()
            if w<.5: parts[i]=el()
            elif w<.7: parts.insert(i,el())
            elif w<.9 and len(parts)>5: del parts[i]
        h=make(); want=full(h); got=Page.follow(old,"http://x.org/a",h); n+=1
        if got:
            used+=1; assert got.drawn or not want.drawn; a,b=flat(want),flat(got)
            if a!=b:
                for x,y in zip(a,b):
                    if x!=y:
                        if isinstance(x,list): q=next((i for i in range(min(len(x),len(y))) if x[i]!=y[i]),None); print("DIFF",len(x),len(y),q,str(x[q])[:300] if q is not None else '',str(y[q])[:300] if q is not None else '')
                        else: print("DIFF",str(x)[-300:],"\n",str(y)[-300:])
                sys.exit("seed %s round %d"%(sys.argv[1:],n))
            old=got
        else: old=want
print("%d changes, %d of them read on from the middle" % (n, used))
if used < n // 3:
    sys.exit("FAIL  it hardly ever reads on from the middle")
print("\nall checks passed")
