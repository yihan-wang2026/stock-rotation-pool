# -*- coding: utf-8 -*-
import re, os, shutil

BASE = r'E:/workbuddy下载文件/复盘选股池'
VER = os.path.join(BASE, '_versions')
os.makedirs(VER, exist_ok=True)

# 提取当前 index.html 的真实样式，保证视觉一致
html = open(os.path.join(BASE, 'index.html'), encoding='utf-8').read()
m = re.search(r'<style>(.*?)</style>', html, re.S)
CSS = m.group(1) if m else ''

# ---- 示例数据（仅用于复刻布局，非真实行情）----
def S(name, code, tag, pos, hl, risk, loc, entry, tp):
    return dict(name=name, code=code, tag=tag, pos=pos, hl=hl, risk=risk, loc=loc, entry=entry, tp=tp)

L_STRICT = [S('示例绩优A','600001','持续盈利·核心壁垒','低位 18%','主业稳健、ROE>15%','行业波动','核心','回调-5%','+15%/+25%'),
            S('示例国资B','600002','国资背景·政策赛道','中位 45%','分红稳定','增速放缓','配置','现价','+15%')]
L_GUOZI  = [S('示例央企C','600003','央企·低估值','低位 12%','估值修复','宏观','卫星','-3%','+20%'),
            S('示例国企D','600004','地方国资','中位 50%','资源属性','周期','卫星','现价','+15%')]
L_DIV    = [S('示例高红E','600005','高股息','低位 22%','股息率>5%','成长弱','防御','-5%','+12%'),
            S('示例红F','600006','稳定分红','中位 40%','现金流好','弹性低','防御','现价','+10%')]
S_STRICT = [S('示例妖G','300001','T-1涨停·破高','高位 88%','资金强','回撤大','短线','不打板','+8%'),
            S('示例妖H','300002','缩量突破','高位 80%','题材热','分歧','短线','分时低吸','+8%')]
S_RELAX  = [S('示例弹I','300003','≥8%·破高','高位 75%','弹性足','波动','短线','回踩','+8%'),
            S('示例弹J','300004','放量','高位 70%','资金关注','追高风险','短线','低吸','+8%')]
S_STRONG = [S('示例强K','300005','今日+8%·成交5亿','高位 82%','强势','高潮','观察','不追','+8%'),
            S('示例强L','300006','放量长阳','高位 78%','主线','分化','观察','等回踩','+8%')]

COLS = ['标的','代码','核心标签','52周位置','核心亮点','风险/备注','定位','参考入场区间','止盈/止损','操作']

def row(r):
    cells = [r['name'], r['code'], r['tag'], r['pos'], r['hl'], r['risk'], r['loc'], r['entry'], r['tp'], '<button class="mini">+自选</button>']
    return '<tr>' + ''.join('<td>%s</td>' % c for c in cells) + '</tr>'

def table(rows):
    head = '<thead><tr>' + ''.join('<th>%s</th>' % c for c in COLS) + '</tr></thead>'
    body = '<tbody>' + ''.join(row(r) for r in rows) + '</tbody>'
    return '<table class="data">' + head + body + '</table>'

def idx_card():
    items = [('上证指数','3210.50','+0.82%','up'),('深证成指','10180.30','+1.05%','up'),('创业板指','2050.12','-0.33%','down')]
    cell = ''
    for n,v,c,d in items:
        cell += '<div class="idx-item"><div class="idx-name">%s</div><div class="idx-val %s">%s</div><div class="idx-chg %s">%s</div></div>' % (n,v,d,c,c)
    return '<div class="card"><h3>大盘指数 <span class="src-badge">实时</span><span class="src-badge">数据 2026-09-25</span></h3><div class="idx-grid">%s</div></div>' % cell

def overview(lc, sc, warn=''):
    w = (' · <span style="color:#f5a623">⚠ %s</span>' % warn) if warn else ''
    return '<div class="card"><h3>选股概览</h3><p class="para">已选出 <b style="color:var(--cyan)">长线绩优股 %d 只</b> · <b style="color:var(--magenta)">短线妖股 %d 只</b>%s</p></div>' % (lc, sc, w)

def linkcards(lc, sc):
    return ('<div class="link-card" data-go="long"><div><span class="lc-t">长线绩优股</span><span class="lc-n">%d</span></div><div><span class="lc-t" style="font-size:11px;color:var(--dim)">点击查询 →</span></div></div>'
            '<div class="link-card" data-go="short"><div><span class="lc-t">短线妖股</span><span class="lc-n">%d</span></div><div><span class="lc-t" style="font-size:11px;color:var(--dim)">点击查询 →</span></div></div>'
            '<div class="sec-title">复盘入口</div>'
            '<div class="link-card" data-go="review"><div class="lc-t">自选股复盘 / 个股复盘详评 / 持仓股复盘</div></div>') % (lc, sc)

def sec(title, rows, sub=''):
    sub_html = ('<p class="muted">%s</p>' % sub) if sub else ''
    return '<div class="card"><h3>%s</h3>%s%s</div>' % (title, sub_html, table(rows))

def note_card():
    return '<div class="card"><h3>持仓调仓备注</h3><p class="para">回调低吸、不追高；短线快进快出、严格止损；不恋战、不补仓摊平。具体纪律以每日复盘为准。</p></div>'

def banner(p):
    return ('<div class="recon-bar">⚠ 重建预览快照 · <b>%s</b> · %s · 形态%s · 非原始存档（原始文件已覆盖丢失），仅复刻该期主页布局，数据为例示</div>'
            % (p['id'], p['date'], p['shape']))

def footer():
    return '<p class="muted" style="text-align:center;margin:18px 0">本页为基于当前版派生的静态重建预览，不连接后端、数据为例示，不代表真实选股结果。</p>'

# 顶部条 + 底部声明样式
EXTRA = '''
.recon-bar{background:#2a2410;color:#f5c451;border:1px solid #5a4a18;padding:8px 12px;border-radius:8px;font-size:12px;margin-bottom:14px;line-height:1.5}
.mini{background:var(--cyan);color:#04121f;border:none;border-radius:6px;padding:3px 8px;font-size:11px;cursor:pointer}
'''

def page(p, home):
    return ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>%s · %s</title><style>%s%s</style></head><body><div class="app">%s%s%s</div></body></html>'
            % (p['id'], p['title'], CSS, EXTRA, banner(p), home, footer()))

# ---- 10 期定义 ----
periods = [
    {'id':'V01','date':'2026-09-24','title':'旧静态版（原始文件）','shape':'A','kind':'orig'},
    {'id':'V02','date':'2026-09-25','title':'最初真实版（数量卡+点击，无自愈）','shape':'A','warn':''},
    {'id':'V03','date':'2026-09-25','title':'对齐截图后（加K线/公式引擎）','shape':'A','warn':''},
    {'id':'V04','date':'2026-09-25','title':'选股修正（放宽+自选）','shape':'A','warn':''},
    {'id':'V05','date':'2026-09-25','title':'主页铺明细第一次（B型）','shape':'B','warn':''},
    {'id':'V06','date':'2026-09-25','title':'只显数量（A型）','shape':'A','warn':''},
    {'id':'V07','date':'2026-09-25','title':'POINTDOT+只显数量（A型）','shape':'A','warn':''},
    {'id':'V08','date':'2026-09-25','title':'显明细第二次（B型）','shape':'B','warn':''},
    {'id':'V09','date':'2026-09-25','title':'恢复到前3次对话前（A型，无自愈）','shape':'A','warn':'数据源暂不可用，已重试'},
    {'id':'V10','date':'2026-09-25','title':'当前线上版（A型+自愈+数量稳定）','shape':'A','warn':''},
]

for p in periods:
    if p.get('kind') == 'orig':
        # V01 直接用真实旧静态版（自包含）
        src = open(os.path.join(BASE, '复盘选股池.html'), encoding='utf-8').read()
        out = src
    else:
        if p['shape'] == 'B':
            lc = len(L_STRICT)+len(L_GUOZI)+len(L_DIV)
            sc = len(S_STRICT)+len(S_RELAX)+len(S_STRONG)
            home = (idx_card() + overview(lc, sc, p.get('warn','')) +
                    sec('① 长线·严格全条件交集', L_STRICT) +
                    sec('② 长线·国资优先放宽池', L_GUOZI) +
                    sec('③ 长线·分红角度补充', L_DIV) +
                    sec('① 短线·严格全条件', S_STRICT, 'T-1 涨停/≥8% + 缩量 + 破30日高 + ≥5亿') +
                    sec('② 短线·国资优先放宽池', S_RELAX, '放宽：T-1 ≥8% + 破30日高 + ≥5亿') +
                    sec('③ 短线·强势候选池', S_STRONG, '今日涨幅≥8% 且 成交额≥5亿') +
                    note_card() +
                    '<div class="sec-title">复盘入口</div><div class="link-card" data-go="review"><div class="lc-t">自选股复盘 / 个股复盘详评 / 持仓股复盘</div></div>')
        else:
            lc = len(L_STRICT)+len(L_GUOZI)+len(L_DIV)
            sc = len(S_STRICT)+len(S_RELAX)+len(S_STRONG)
            home = idx_card() + overview(lc, sc, p.get('warn','')) + linkcards(lc, sc)
        out = page(p, home)
    fn = os.path.join(VER, p['id'] + '.html')
    open(fn, 'w', encoding='utf-8').write(out)
    print('written', os.path.basename(fn), len(out), 'bytes')

print('DONE')
