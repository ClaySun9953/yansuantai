# 演算台（云端版）

Streamlit 单页应用：六爻、奇门遁甲为主盘，紫微斗数、大六壬为辅助参考。
全部计算在本机/服务器完成，不依赖任何外部接口。

## 部署到 Streamlit Cloud

1. 新建 GitHub 仓库，把本目录下**所有文件**上传（保持目录结构）
2. 打开 https://share.streamlit.io → New app
3. 选择仓库与分支，**Main file path 填 `app.py`**
4. Advanced settings → Python version 选 **3.11 或 3.12**
   （不要选 3.13+，ephem 可能没有对应 wheel）
5. Deploy，等待依赖自动安装完成

无需配置 Secrets，也不需要任何 API Key。

## 目录说明

```
app.py               主界面
core_engine.py       节气/四柱/奇门/六爻
liuren_engine.py     大六壬
ziwei_engine.py      紫微斗数
location_data.py     内置城市坐标表
run.py               本地启动脚本（云端不会用到）
requirements.txt     依赖（6 个，锁定版本）
legacy/              已弃用算法存档，不被 import
.streamlit/config.toml  主题与服务器配置
```

## 说明

- 依赖只有 6 个，且全部为跨平台包
- 地点输入：选择内置城市，或手动输入经纬度
- 若部署后页面空白，检查 Python 版本是否为 3.11/3.12
