# 复盘选股池

长线绩优股 / 短线妖股筛选工作台（移动端 H5）。

## 本地运行
需要 Python 3，零第三方依赖：
```bash
python server.py
# 浏览器打开 http://127.0.0.1:8000
```

`index.html` 是主界面，`server.py` 提供行情接口（腾讯 / 东方财富）。

> 注意：GitHub Pages 只能托管静态页面，页面可打开但行情接口需要本地运行 `server.py` 才有数据。

## 目录
- `index.html` — 最后一版主界面
- `server.py` — 后端行情接口
- `_versions/` — 历史版本存档
