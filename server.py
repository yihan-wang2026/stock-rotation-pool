# -*- coding: utf-8 -*-
"""
复盘选股池 · 后端代理
- 托管前端静态文件（同目录 index.html）
- 多源数据：腾讯(行情/指数/K线) + 东财数据中心(datacenter-web 业绩/每股指标)
- 同源调用解决跨域；带重试/缓存/代理兜底
- 选股逻辑：
    条件2量化 = 东财最新财报(营收/净利/BPS/每股现金流) ∩ 腾讯实时(价/涨跌幅/总市值→总股本)
    短线妖股   = 腾讯全市场快照(涨幅≥8% & 成交额≥5亿) ∩ K线(T-1 涨停/量缩/破30日高/7日开盘)
- 运行：python server.py   （部署时平台注入 PORT 环境变量）
"""
import os, sys, json, time, ssl, re, math, urllib.request, urllib.parse, threading, subprocess, concurrent.futures as cf
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", "8000"))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
_cache = {}
_lock = threading.RLock()
_flocks = {}  # 防并发重复构建
_proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
_ssl_ctx = ssl.create_default_context(); _ssl_ctx.check_hostname = False; _ssl_ctx.verify_mode = ssl.CERT_NONE
EMW = "https://datacenter-web.eastmoney.com"

def cache_get(key, ttl):
    with _lock:
        v = _cache.get(key)
        if v and (time.time() - v[1]) < ttl:
            return v[0]
    return None

def cache_set(key, val, ttl):
    with _lock:
        _cache[key] = (val, time.time())

def _fetch_urllib(url, timeout):
    handlers = []
    if _proxy:
        handlers.append(urllib.request.ProxyHandler({"http": _proxy, "https": _proxy}))
    handlers.append(urllib.request.HTTPSHandler(context=_ssl_ctx))
    op = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://gu.qq.com/"})
    with op.open(req, timeout=timeout) as r:
        return r.read()

def _fetch_curl(url, timeout):
    out = subprocess.run(["curl", "-sL", "-m", str(timeout), "-A", UA, "-e", "https://gu.qq.com/", url],
                         capture_output=True, timeout=timeout + 5)
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError("curl rc=%s" % out.returncode)
    return out.stdout

def _is_json(raw):
    try:
        json.loads(raw)
        return True
    except Exception:
        return False

def http_get(url, timeout=15, ttl=30, encoding="utf-8", retries=3, valid=None):
    key = ("h", url)
    hit = cache_get(key, ttl)
    if hit is not None:
        return hit
    for _ in range(retries):
        for fn in (_fetch_urllib, _fetch_curl):
            try:
                raw = fn(url, timeout)
                if raw and raw.strip():
                    txt = raw.decode(encoding, "ignore") if isinstance(raw, bytes) else raw
                    if valid and not valid(txt):
                        # 非预期响应（如封禁页/HTML 报错）不缓存，避免污染后续请求
                        cache_set(key, None, 5)
                        continue
                    cache_set(key, txt, ttl)
                    return txt
            except Exception:
                pass
        time.sleep(0.3)
    return None

# ---------------- 腾讯 行情/指数/K线 ----------------
def tx_code(code):
    code = code.strip()
    # 调用方已显式带 sh/sz 前缀时，尊重其选择（sz000001=平安银行，sh000001=上证指数）
    if code.startswith(("sh", "sz")):
        return code
    if code in ("000001", "000300", "000688"):
        return "sh" + code
    if code.startswith("399"):
        return "sz" + code
    return ("sh" if code[0] == "6" else "sz") + code

def parse_tx_line(line):
    try:
        s = line.split('="', 1)[1].rstrip('";')
    except Exception:
        return None
    p = s.split("~")
    if len(p) < 6:
        return None
    try:
        price = float(p[3]); preclose = float(p[4]); openp = float(p[5])
    except Exception:
        return None
    ts_i = None
    for i, x in enumerate(p):
        if len(x) == 14 and x.isdigit():
            ts_i = i; break
    change = pct = high = low = amount = None
    ts = p[ts_i] if ts_i is not None else None  # 行情时间戳 YYYYMMDDHHMMSS
    if ts_i is not None:
        try:
            change = float(p[ts_i + 1]); pct = float(p[ts_i + 2])
            high = float(p[ts_i + 3]); low = float(p[ts_i + 4])
            combo = p[ts_i + 5].split("/")
            if len(combo) >= 3:
                amount = float(combo[2])
        except Exception:
            pass
    # 量额：combo = 价格/成交量(手)/成交额(元)
    volume = amount = None
    try:
        if len(p) > 36 and p[36]: volume = float(p[36])
        elif len(p) > 6 and p[6]: volume = float(p[6])
    except Exception:
        pass
    try:
        if amount is None and len(p) > 37 and p[37]: amount = float(p[37]) * 10000.0
    except Exception:
        pass
    def f(i):
        try:
            return float(p[i]) if len(p) > i and p[i] not in ("", None) else None
        except Exception:
            return None
    # qt.gtimg.cn 个股字段固定索引（与 ts_i 无关，避免时间戳位置漂移导致错位）
    turnover = f(38)     # 换手率 %
    pe = f(39)           # 市盈率(动)
    amplitude = f(43)    # 振幅 %
    pb = f(46)           # 市净率
    limit_up = f(47)     # 涨停价
    limit_down = f(48)   # 跌停价
    volratio = f(49)     # 量比
    avgprice = f(51)     # 当日均价
    # 市值（亿元）：44=流通市值，45=总市值
    mktcap = ltmktcap = 0.0
    try:
        if len(p) > 44 and p[44]: ltmktcap = float(p[44])
        if len(p) > 45 and p[45]: mktcap = float(p[45])
    except Exception:
        pass
    return {
        "name": p[1], "code": p[2], "price": price, "preclose": preclose, "open": openp,
        "change": change, "pct": pct, "high": high, "low": low, "ts": ts,
        "volume": volume, "amount": amount, "mktcap": mktcap, "ltmktcap": ltmktcap,
        "turnover": turnover, "amplitude": amplitude, "pe": pe, "pb": pb,
        "volratio": volratio, "avgprice": avgprice,
        "limit_up": limit_up, "limit_down": limit_down,
    }

def api_quote(codes):
    codes = [c.strip() for c in codes if c.strip()]
    if not codes:
        return {"rc": 0, "data": []}
    q = ",".join(tx_code(c) for c in codes)
    raw = http_get("https://qt.gtimg.cn/q=%s" % q, ttl=20, encoding="gbk")
    if not raw:
        return {"rc": -1, "err": "行情源暂不可用", "data": []}
    out = []
    for line in raw.split(";"):
        line = line.strip()
        if not line or "=" not in line:
            continue
        rec = parse_tx_line(line)
        if rec:
            out.append(rec)
    return {"rc": 0, "data": out, "source": "tencent"}

def api_indices():
    # 多指数覆盖主流大盘指数，与通达信等行情终端保持一致
    codes = "sh000001,sz399001,sz399006,sh000688,sh000016,sh000300,sh000905,sh000852,bj899050"
    raw = http_get("https://qt.gtimg.cn/q=" + codes, ttl=10, encoding="gbk")
    if not raw:
        return {"rc": -1, "err": "指数源暂不可用"}
    name_map = {
        "000001": "上证指数", "399001": "深证成指", "399006": "创业板指",
        "000688": "科创50", "000016": "上证50", "000300": "沪深300",
        "000905": "中证500", "000852": "中证1000", "899050": "北证50",
    }
    out = []
    for line in raw.split(";"):
        rec = parse_tx_line(line.strip())
        if rec:
            rec["name"] = name_map.get(rec["code"], rec["name"])
            out.append(rec)
    return {"rc": 0, "data": out, "source": "tencent"}

# 首页三大指数迷你走势（日K收盘序列），独立接口：失败不影响指数主数据渲染
_IDX_SPARK_CODES = ["000001", "399001", "399006"]
def api_index_spark():
    # 缓存依赖 _kline_sina 内部的 http 层缓存（ttl=300s），此处不再二次缓存
    def one(c):
        try:
            arr = _kline_sina(c, "day", 20)
            if arr:
                return c, [round(x["close"], 2) for x in arr[-20:]]
        except Exception:
            pass
        return c, None
    out = {}
    try:
        with cf.ThreadPoolExecutor(max_workers=3) as ex:
            for c, v in ex.map(one, _IDX_SPARK_CODES):
                if v:
                    out[c] = v
    except Exception:
        pass
    res = {"rc": 0 if out else -1, "data": out, "source": "sina"}
    return res

def norm_code(code):
    """归一化为纯数字代码：兼容前端传入的 sh600519 / 600519 两种形式"""
    code = code.strip().lower()
    if code.startswith("sh") or code.startswith("sz"):
        code = code[2:]
    return code

def _em_secid(code):
    c = norm_code(code)
    return ("1" if c[0] == "6" else "0") + "." + c

# 新浪 K 线（独立数据源，day/week/month；部署端腾讯 appstock 被限制时作为主源）
_SINA_SCALE = {"day": 240, "week": 1200, "month": 5200}
def _kline_sina(code, period, limit):
    if period not in _SINA_SCALE:
        return None
    sym = tx_code(code)
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
           "?symbol=%s&scale=%d&ma=no&datalen=%d" % (sym, _SINA_SCALE[period], limit))
    raw = http_get(url, timeout=15, ttl=300, encoding="gbk", retries=1, valid=_is_json)
    if not raw:
        return None
    try:
        arr = json.loads(raw)
    except Exception:
        return None
    if not isinstance(arr, list):
        return None
    out = []
    for x in arr:
        try:
            out.append({"date": x["day"], "open": float(x["open"]), "close": float(x["close"]),
                        "high": float(x["high"]), "low": float(x["low"]), "vol": float(x["volume"])})
        except Exception:
            continue
    return out or None

# 东财 push2his K 线（部署端已验证可达 datacenter-web，push2his 同源兜底）
_EM_KLT = {"day": 101, "week": 102, "month": 103, "m5": 5, "m15": 15, "m30": 30, "m60": 60, "tick": 1}
def _kline_em(code, period, limit):
    klt = _EM_KLT.get(period, 101)
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
           "&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56&klt=%d&fqt=0&end=20500101&lmt=%d"
           % (_em_secid(code), klt, limit))
    raw = http_get(url, timeout=15, ttl=300, encoding="utf-8", retries=1, valid=_is_json)
    if not raw:
        return None
    try:
        j = json.loads(raw)
    except Exception:
        return None
    data = j.get("data")
    if not isinstance(data, dict):
        return None
    klines = data.get("klines") or []
    out = []
    for s in klines:
        p = s.split(",")
        if len(p) < 6:
            continue
        try:
            out.append({"date": p[0], "open": float(p[1]), "close": float(p[2]),
                        "high": float(p[3]), "low": float(p[4]), "vol": float(p[5])})
        except Exception:
            continue
    return out or None

# 腾讯 appstock K 线（本地/部分环境可用，部署端常受限，作为末位兜底）
def _kline_tx(code, period, limit):
    tc = tx_code(code)
    if period == "tick":
        urls = ["https://web.ifzq.gtimg.cn/appstock/app/minute/query?code=%s" % tc]
    elif period in ("day", "week", "month"):
        urls = [
            "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/kline/kline?param=%s,%s,,,%d" % (tc, period, limit),
            "https://web.ifzq.gtimg.cn/appstock/app/kline/kline?param=%s,%s,,,%d" % (tc, period, limit),
        ]
    else:
        urls = [
            "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/kline/mkline?param=%s,%s,,%d" % (tc, period, limit),
            "https://web.ifzq.gtimg.cn/appstock/app/kline/mkline?param=%s,%s,,%d" % (tc, period, limit),
        ]
    for u in urls:
        raw = http_get(u, timeout=15, ttl=300, encoding="utf-8", retries=1)
        if not raw:
            continue
        try:
            j = json.loads(raw)
        except Exception:
            continue
        data = j.get("data")
        if not isinstance(data, dict):
            continue
        node = data.get(tc)
        if not isinstance(node, dict):
            continue
        arr = node.get(period) or node.get("qfq" + period) or []
        if not arr:
            for k, v in node.items():
                if isinstance(v, list) and v and isinstance(v[0], list):
                    arr = v
                    break
        out = []
        for x in arr:
            if not isinstance(x, list) or len(x) < 6:
                continue
            try:
                out.append({"date": x[0], "open": float(x[1]), "close": float(x[2]),
                            "high": float(x[3]), "low": float(x[4]), "vol": float(x[5])})
            except Exception:
                continue
        if out:
            return out
    return None

def api_kline(code, period, limit=240):
    # 优先级：新浪(独立源) → 东财push2his(部署端可达) → 腾讯appstock(末位兜底)
    if period in ("day", "week", "month"):
        sources = [("sina", _kline_sina), ("eastmoney", _kline_em), ("tencent", _kline_tx)]
    else:
        sources = [("eastmoney", _kline_em), ("tencent", _kline_tx), ("sina", _kline_sina)]
    last_err = "K线源暂不可用"
    for name, fn in sources:
        try:
            res = fn(code, period, limit)
        except Exception as e:
            last_err = "%s 异常: %s" % (name, e)
            res = None
        if res:
            return {"rc": 0, "code": code, "period": period, "data": res, "source": name}
    return {"rc": -1, "err": last_err, "code": code, "period": period}

# ---------------- 东财数据中心（业绩/每股指标） ----------------
def em_query(report, columns, flt="", page=1, ps=5000):
    url = ("%s/api/data/v1/get?reportName=%s&columns=%s&pageSize=%d&pageNumber=%d&source=WEB&client=WEB"
           % (EMW, report, urllib.parse.quote(columns, safe=","), ps, page))
    if flt:
        url += "&filter=" + urllib.parse.quote("(" + flt + ")", safe="=()")
    raw = http_get(url, timeout=15, ttl=86400, encoding="utf-8", retries=2)
    if not raw:
        return ([], 0)
    try:
        j = json.loads(raw)
        res = j.get("result") or {}
        return (res.get("data") or [], res.get("count") or 0)
    except Exception:
        return ([], 0)

def get_latest_report_date(ttl=86400):
    key = "em_date"
    hit = cache_get(key, ttl)
    if hit:
        return hit
    d, _ = em_query("RPT_F10_FINANCE_MAINFINADATA", "REPORT_DATE", page=1, ps=1)
    if d and d[0].get("REPORT_DATE"):
        dt = str(d[0]["REPORT_DATE"])[:10]
        cache_set(key, dt, ttl)
        return dt
    return None

def _num(v):
    try:
        return float(v) if v not in (None, "") else 0.0
    except Exception:
        return 0.0

def get_fund_universe(ttl=86400):
    key = "em_fund"
    hit = cache_get(key, ttl)
    if hit is not None:
        return hit
    # 防并发重复构建
    with _lock:
        hit = cache_get(key, ttl)
        if hit is not None:
            return hit
        if _flocks.get("fund"):
            return _flocks["fund"]
    flt_future = {}
    _flocks["fund"] = flt_future
    try:
        dt = get_latest_report_date()
        if not dt:
            return {}
        cols = "SECURITY_CODE,SECURITY_NAME_ABBR,TOTALOPERATEREVE,PARENTNETPROFIT,BPS,MGJYXJJE,TOTAL_SHARE,REPORT_DATE"
        data, total = em_query("RPT_F10_FINANCE_MAINFINADATA", cols, "REPORT_DATE='%s'" % dt, 1, 5000)
        rows = list(data)
        pages = max(1, (total + 4999) // 5000)
        if pages > 1:
            with cf.ThreadPoolExecutor(max_workers=6) as ex:
                futs = [ex.submit(em_query, "RPT_F10_FINANCE_MAINFINADATA", cols,
                                  "REPORT_DATE='%s'" % dt, p, 5000) for p in range(2, pages + 1)]
                for f in cf.as_completed(futs):
                    d, _ = f.result()
                    rows.extend(d)
        out = {}
        for r in rows:
            code = (r.get("SECURITY_CODE") or "")
            name = (r.get("SECURITY_NAME_ABBR") or "")
            # 沪深A股：沪主板60 / 深主板·中小00 / 创业板30；排除 科创68 / 北交8·4 / 其它字母代码
            if not re.match(r'^(60|00|30)\d{4}$', code):
                continue
            if is_st(name):
                continue
            out[code] = {
                "name": name,
                "rev": _num(r.get("TOTALOPERATEREVE")),
                "np": _num(r.get("PARENTNETPROFIT")),
                "bps": _num(r.get("BPS")),
                "cf": _num(r.get("MGJYXJJE")),
                "share": _num(r.get("TOTAL_SHARE")),
            }
        # 关键：数据源不可达时 out 为空，禁止写入缓存，否则空结果会被缓存 24h 污染后续所有请求
        if out:
            cache_set(key, out, ttl)
        return out
    finally:
        _flocks.pop("fund", None)

# ---------------- 腾讯批量行情（分块并行） ----------------
def quote_codes(codes):
    codes = [c for c in codes if re.match(r'^\d{6}$', c)]
    chunks = [codes[i:i + 300] for i in range(0, len(codes), 300)]
    res = {}
    if not chunks:
        return res
    def w(ch):
        return api_quote(ch).get("data") or []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for data in ex.map(w, chunks):
            for rec in data:
                res[rec["code"]] = rec
    return res

_qlock = threading.Lock()
def get_all_quote(ttl=60):
    hit = cache_get("all_quote", ttl)
    if hit is not None:
        return hit
    with _qlock:
        hit = cache_get("all_quote", ttl)
        if hit is not None:
            return hit
        res = quote_codes(list(get_fund_universe().keys()))
        # 仅在有数据时缓存；为空（行情源暂不可达）不缓存，避免瞬时失败污染 60s 缓存
        if res:
            cache_set("all_quote", res, ttl)
        return res

# ---------------- 选股：长线绩优 ----------------
def is_st(name):
    return bool(name) and ("ST" in name or "*ST" in name or "退" in name)

def tag_guo(name):
    kw = ["国资", "央企", "集团", "中字", "国新", "汇金", "中电", "中化", "中铁", "中车",
          "中船", "中航", "中核", "中铝", "中冶", "中粮", "中国", "国家"]
    return any(k in (name or "") for k in kw)

def long_pool():
    fund = get_fund_universe()
    if not fund:
        # 基本面数据源（东财）不可达：明确告知，避免前端误判为“无符合标的”
        return {"strict": [], "guozi": [], "div": [],
                "note": "基本面数据源（东财）暂不可用，已重试，请稍后再试"}
    # 条件2 · 基本面量化（营收/净利/BPS/每股现金流）——绩优硬门槛
    fin = []
    for code, f in fund.items():
        if not (3e8 <= f["rev"] <= 2e10):        # 营收 3–200亿
            continue
        if not (1e6 <= f["np"] <= 1e10):          # 净利 0.01–100亿（持续盈利）
            continue
        if not (f["bps"] > 0.01):                 # 每股净资产 > 0（资产安全）
            continue
        if not (f["cf"] > 0.1):                   # 每股现金流 > 0.1（真实现金流）
            continue
        fin.append((code, f))
    codes = [c for c, _ in fin]
    q = quote_codes(codes)  # 实时报价可能为空（腾讯不可达时降级处理）
    # 先构造“基本面达标”全集（不依赖实时报价），实时字段缺失则标记 None
    base = []
    for code, f in fin:
        qq = q.get(code)
        price = qq.get("price") if qq else None
        pct = qq.get("pct") if qq else None
        mktcap = qq.get("mktcap") if qq else 0
        tot = (mktcap / price) if (qq and mktcap and price) else (f["share"] / 1e8)
        base.append({
            "code": code, "name": f["name"], "price": price, "pct": pct,
            "guo": tag_guo(f["name"]), "totalshare": round(tot, 2) if tot else None,
            "rev": f["rev"], "np": f["np"], "bps": f["bps"], "cf": f["cf"],
        })
    # 分层（对齐《选股条件.md》；KDJ 暂不计入筛选）
    # ① 严格全条件 = 条件2 量化全条件：价3-18元 / 涨3-11% / 股本0.5-8亿；国资为“优先”非硬性门槛
    # ② 国资优先放宽池（仅财务门槛，放宽价/涨幅/股本）
    # ③ 分红角度补充（国资 或 高BPS 且 正现金流）
    strict, guozi, div = [], [], []
    for r in base:
        price = r["price"]; pct = r["pct"]; tot = r["totalshare"]
        price_ok = (price is not None and 3 <= price <= 18)
        pct_ok   = (pct is not None and 3 <= pct <= 11)
        tot_ok   = (tot is not None and 0.5 <= tot <= 8)
        if price_ok and pct_ok and tot_ok:
            strict.append(r)
        if r["guo"]:
            guozi.append(r)
        if (r["guo"] or r["bps"] >= 3) and r["cf"] > 0:
            div.append(r)
    # 兜底：三层皆空（多为实时源缺失或当日无信号）时，回退展示基本面达标池，保证页面有内容
    if not (strict or guozi or div):
        div = sorted(base, key=lambda r: (r["guo"], r["bps"]), reverse=True)
    div.sort(key=lambda r: (r["guo"], r["bps"]), reverse=True)
    # strict / guozi 内国资优先排序
    strict.sort(key=lambda r: (r["guo"], r["pct"] or 0), reverse=True)
    guozi.sort(key=lambda r: (r["guo"], r["pct"] or 0), reverse=True)
    return {"strict": strict[:40], "guozi": guozi[:40], "div": div[:40]}

# ---------------- 选股：短线妖股 ----------------
def short_pool():
    q = get_all_quote()
    if not q:
        # 行情源（腾讯全市场快照）不可达：明确告知，避免前端误判为“无信号”
        return {"strict": [], "relaxed": [], "strong": [],
                "note": "行情数据源（腾讯）暂不可用，已重试，请稍后再试"}
    # 候选：今日涨幅≥8% 且 成交额≥5亿 且 沪深A股 非ST（妖股启动日的典型特征）
    cand = []
    for code, rec in q.items():
        name = rec.get("name") or ""
        if is_st(name):
            continue
        if not re.match(r'^(60|00|30)\d{4}$', code):
            continue
        if (rec.get("pct") or 0) < 8:
            continue
        if (rec.get("amount") or 0) < 5e8:
            continue
        cand.append(code)
    cand = cand[:120]  # 限定K线核验规模

    def chk(code):
        kl = api_kline(code, "day", 40).get("data", [])
        if len(kl) < 8:
            return None
        t1, t2 = kl[-2], kl[-3]
        t1_pct = (t1["close"] / t1["open"] - 1) * 100 if t1["open"] else 0
        vol_ok = t1["vol"] < t2["vol"]                       # T-1 量 < T-2 量（缩量）
        window = [x["close"] for x in kl[-31:-1]]
        brk = t1["close"] >= max(window)                    # T-1 破30日新高
        t1_amt = t1["vol"] * t1["close"] * 100
        amt_ok = t1_amt >= 5e8                              # T-1 成交额 ≥5亿
        open7, open_t = kl[-8]["open"], kl[-1]["open"]
        seven = (open_t / open7 - 1) * 100 if open7 else 0  # 7日开盘涨跌幅
        rec = q.get(code, {})
        r = {
            "code": code, "name": rec.get("name"), "price": rec.get("price"),
            "pct": rec.get("pct"), "guo": tag_guo(rec.get("name")),
            "t1_pct": round(t1_pct, 2), "t1_amt_yi": round(t1_amt / 1e8, 2),
            "seven_open_pct": round(seven, 2),
        }
        # 三档判定
        r["strict"] = (t1_pct >= 8 and vol_ok and brk and amt_ok and -8 <= seven <= -5)
        r["relaxed"] = (t1_pct >= 8 and brk and amt_ok)     # 放宽：去掉缩量+7日约束
        r["strong"] = True                                  # 候选本身即今日强势
        return r

    recs = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for res in ex.map(chk, cand):
            if res:
                recs.append(res)
    recs.sort(key=lambda r: (r["pct"] or 0), reverse=True)
    strict = [r for r in recs if r["strict"]][:25]
    relaxed = [r for r in recs if r["relaxed"]][:25]
    strong = [r for r in recs if r["strong"]][:25]
    return {"strict": strict, "relaxed": relaxed, "strong": strong}

# ---------------- 大盘宽度 ----------------
def api_market():
    q = get_all_quote()
    up = down = lu = ld = 0
    for rec in q.values():
        pct = rec.get("pct")
        if pct is None:
            continue
        if pct > 0:
            up += 1
        elif pct < 0:
            down += 1
        if pct >= 9.9:
            lu += 1
        if pct <= -9.9:
            ld += 1
    return {"up": up, "down": down, "limit_up": lu, "limit_down": ld, "source": "tencent"}

# ---------------- HTTP ----------------
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            self._do_GET_inner()
        except Exception as e:
            self._send(200, {"rc": -1, "err": "服务内部错误: %s" % e})

    def _do_GET_inner(self):
        parsed = urllib.parse.urlparse(self.path)
        path, qs = parsed.path, urllib.parse.parse_qs(parsed.query)
        if path in ("/", "/index.html"):
            fp = os.path.join(BASE, "index.html")
            if os.path.exists(fp):
                with open(fp, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            else:
                self._send(404, "index.html not found")
            return
        if path == "/api/indices":
            self._send(200, api_indices()); return
        if path == "/api/index_spark":
            self._send(200, api_index_spark()); return
        if path == "/api/market":
            self._send(200, api_market()); return
        if path == "/api/quote":
            self._send(200, api_quote((qs.get("codes", [""])[0]).split(","))); return
        if path == "/api/kline":
            self._send(200, api_kline(qs.get("code", [""])[0], qs.get("period", ["day"])[0])); return
        if path == "/api/screen":
            typ = qs.get("type", ["long"])[0]
            hit = cache_get("screen_" + typ, 120)
            if hit is None:
                hit = long_pool() if typ == "long" else short_pool()
                # 仅在数据有效（含标的）时缓存；数据源彻底不可用（note 提示/全空）不缓存，避免瞬时失败污染 120s 缓存
                valid = hit.get("note") is None and any(hit.get(k) for k in ("strict", "guozi", "div", "relaxed", "strong"))
                if valid:
                    cache_set("screen_" + typ, hit, 120)
            self._send(200, {"rc": 0, "data": hit, "type": typ, "source": "eastmoney+tencent"}); return
        fp = os.path.join(BASE, path.lstrip("/"))
        if os.path.isfile(fp):
            ctype = "text/css; charset=utf-8" if fp.endswith(".css") else "application/javascript; charset=utf-8"
            with open(fp, "rb") as f:
                self._send(200, f.read(), ctype)
            return
        self._send(404, {"rc": -1, "err": "not found"})

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
