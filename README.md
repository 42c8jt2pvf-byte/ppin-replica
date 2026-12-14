# PPin Replica（开源复刻版）

Windows 截图 / 标注 / 贴图 / 取字 / 翻译 / 滚动截图 / 表格识别 / 公式识别 / 录屏 工具。
交互按 PixPin 的操作习惯实现，代码与图标为本项目独立编写，不含任何第三方程序的代码或素材。

## 界面

| PixPin 深色 | 中性浅色 |
| :---: | :---: |
| ![editor dark](docs/screenshots/editor-dark.png) | ![editor light](docs/screenshots/editor-light.png) |
| ![quickbar dark](docs/screenshots/quickbar-dark.png) | ![quickbar light](docs/screenshots/quickbar-light.png) |
| ![settings dark](docs/screenshots/settings-dark.png) | ![settings light](docs/screenshots/settings-light.png) |

## 功能

| 能力 | 说明 | 模块 |
| :--- | :--- | :--- |
| 框选截图 | 冻结屏幕、放大镜取色、方向键微调、Enter 完成 | `overlay.py` |
| 标注 | 矩形 / 椭圆 / 箭头 / 画笔 / 荧光笔 / 文字 / 马赛克 / **模糊** / **序号**，颜色与线宽可选，Ctrl+Z 撤销 | `annotate.py` |
| 贴图 | 置顶、拖动、把手缩放、滚轮缩放、Ctrl+滚轮透明度、**鼠标穿透**、中键复位、右键取字/翻译 | `pin.py` |
| 贴图栏 | 缩略图横向列表，点击置前、右键关闭、空列表自动隐藏 | `pinbar.py` |
| 滚动截图 | 自动滚轮 + 像素重叠拼接，到底自动停止 | `scroll.py` |
| 取字 | Windows 自带 OCR（离线） | `ocr.py` |
| 表格识别 | 词框聚类 → CSV / Markdown | `table.py` |
| 公式识别 | OCR + 符号映射 → LaTeX（启发式） | `formula.py` |
| 录屏 | ffmpeg gdigrab，区域录制、暂停/继续、HUD 计时 | `record.py` `record_ui.py` |
| 录制剪辑 | 裁剪、转 GIF | `record_ui.py` |
| 选区动作条 | 松手弹出「标注/复制/贴图/取字/翻译/保存」，Enter 直接进标注 | `overlay.py` |
| 托盘 / 热键 | `Ctrl+Alt+A` 截图、`Ctrl+Alt+P` 贴图、`Ctrl+Alt+O` 取字、`Ctrl+Alt+T` 恢复穿透，改完即时重绑 | `app.py` |
| 设置 | 热键录入、主题、语言（中/英）、开机自启、API 连通性测试 | `settings_ui.py` |

## 运行

```powershell
python -m pip install -r requirements.txt
python main.py
```

自检：

```powershell
python -m ppin --selftest
```

打包：

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

## 配置

`%APPDATA%\PPin Pro\config.json`（首次运行写入默认值）。仓库里也带了一份参考 `config.example.json`。

## 坐标与 DPI

- Qt 坐标是逻辑像素，mss 位图是物理像素；`Shot.dpr` 保存比例。
- `Shot.crop(rect)` 收逻辑矩形、返回物理像素图；`Shot.physical_global(rect)` 给 gdigrab 的 `offset_x/offset_y`。
- 本机实测 3840×2160 / dpr 1.75：400×240 逻辑选区裁出 700×420 物理像素，与预期一致。

## 已知边界

- 滚动截图对 sticky/fixed 表头会重复；每帧整屏抓取约 0.65 s，40 帧约 26 s。
- 表格识别按词框 x 聚类切列，合并单元格会落到首列；公式只做上下标与 `a/b` 启发式，嵌套分式/矩阵不还原。
- 录屏无系统声音时自动回退无声；有 `virtual-audio-capturer` 才会录到音频。
- OCR 用系统语言包，`zh-Hans` 需在 Windows 里装中文 OCR 组件。
- 多屏不同缩放时按主屏 dpr 计算，混合 DPI 场景未实机验证。

## 设计参考

对标 Flameshot / ksnip / ShareX / Greenshot / Snipaste / ScreenToGif / Shottr / CleanShot 的公开行为，
取舍与来源见 [`docs/REFERENCES.md`](docs/REFERENCES.md)（22 条来源链接，12 项现在做、6 项以后做、5 项不做）。
本轮落地的是序号（Flameshot CircleCounter）、真模糊（kIA/Flameshot 像素化）、
选区动作条（ShareX QuickTask）、贴图穿透（Snipaste）。

## 许可

GPL-3.0-or-later，见 `LICENSE`。代码与图标为本仓库原创实现；不含 PixPin 或其它第三方程序的代码与素材。

## OCR 与大模型

两条取字路径，设置里切换，托盘菜单也能切（OCR 引擎）：

| 引擎 | 说明 | 依赖 |
| :--- | :--- | :--- |
| `windows` | Windows.Media.Ocr，离线、无模型；冷启动约 144–410 ms，热态 **28–29 ms**（900×240 图） | Windows 语言包 |
| `vlm` | 截图 base64 发给 OpenAI 兼容 `/chat/completions` 的视觉模型 | 支持 `image_url` 的模型 |
| `auto` | 先 Windows，失败再大模型（默认） | 两者其一 |

- 翻译：`/translate` 走 chat 模型，提示词只求译文。
- 表格：`windows` 用词框聚类出 CSV，`vlm` 直接让模型出 CSV。
- 公式：`windows` 用符号映射出 LaTeX，识别为空时自动回退到视觉模型。

配置字段：

```json
{
  "ocr_engine": "auto",
  "ocr_lang": "zh-Hans",
  "api": {
    "base_url": "https://your-gateway/v1",
    "api_key": "sk-...",
    "model": "chat-model",
    "vision_model": "vision-model"
  }
}
```

`vision_model` 留空则复用 `model`（要求该模型支持图片输入）。

实测（本机）：

```
windows engine: windows  chars 44  过滤器需要更换 FF 一 2048
vlm engine:     vlm      MOCK_TEXT（mock 服务，校验请求含 data:image/png;base64）
auto engine:    windows
table vlm / formula vlm: MOCK_TEXT
```

### 真实网关实测（本机，2026-12-14）

```
Windows OCR 冷启动 410 ms / 热态 29 ms
翻译（auto/deepseek-v4.1-flash，HTTPS 网关）      1.8 s   "The filter element needs replacing." -> 滤芯需要更换。
视觉 OCR（auto/deepseek-v4.1-flash，900x240 图）  2.6 s   "过滤器需要更换 FF-2048 / Replace the filter element"
```

网关证书绑定域名时，设置里 `api.insecure = true` 可跳过校验（仅限自有网关）。
