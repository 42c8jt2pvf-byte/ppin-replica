# PARITY — ppin 与 PixPin 的功能差距矩阵

> 口径：只回答「PixPin 有、ppin 有没有、差在哪」。
> 快照：2026-12-15 00:20，对标 PixPin 3.7.4.5（本机安装）。
> 证据列改用 `文件:符号`（行号在 UI 改版后已整体位移一次，符号名稳定）。

## 证据来源

| 编号 | 来源 | 取到的内容 |
| :--- | :--- | :--- |
| E1 | `projects/pixpin-replica/ppin/*.py` | 27 个模块的实际实现 |
| E2 | `C:\Users\16891\AppData\Local\Programs\PixPin\`（3.7.4.5） | 模块 DLL 名、`language/*.qm`、`model/*.onnx` |
| E3 | `%LOCALAPPDATA%\PixPin\Config\PixPinConfig.json` | 用户实际改过的功能键：动作、标注、录制、自启、翻译 |
| E4 | `%LOCALAPPDATA%\PixPin\pixpin.log` | 运行期模块：`PixOcrRunner`、`UiRegionDetectorThreadWarp`、`PixPinAction`、`ShotInfoBar` |
| E5 | pixpin.com/zh-hans/features/* | 公开功能页与设置页分组 |

优先级：**P0** 主链路（截图 → 标注 → 贴图 → 取字 → 翻译）；**P1** 重度使用立刻缺；**P2** 会员向 / 长尾。

## 差距矩阵

| 功能 | PixPin 行为 | 复刻现状 | 证据 | 优先级 |
| :--- | :--- | :--- | :--- | :--- |
| 框选截图（矩形） | 快捷键起，冻结全屏、拖框、方向键微调、Enter 完成 | 已实现 | `overlay.py:SelectionOverlay`、`overlay.py:keyPressEvent`（方向键 1px/Shift 10px）、`capture.py:grab_screen` | P0 |
| 选区模式扩展 | 自由/多边形/多窗口，自动框住按钮与窗口 | 缺失 | 只有 QRect 拖拽；无 `UiRegionDetector` 对应物 | P1 |
| 放大镜 + 取色 | 放大镜跟随，含像素坐标与 `#RRGGBB` | 已实现 | `overlay.py:_draw_magnifier`（108 px / 4×，色值标签） | P0 |
| 标注：矩形 / 椭圆 | 基础形状 | 已实现 | `annotate.py:ShapeItem`、`Editor.TOOLS` | P0 |
| 标注：箭头 | 直线与折线，折点可拖 | 部分 | `annotate.py:ArrowItem` 单段直线 + 两条箭头边，无折点 | P0 |
| 标注：文字 | 字号、粗体、描边、二次编辑 | 部分 | `annotate.py:begin_stroke` 建可编辑 `QGraphicsTextItem`，字号固定 14 pt，无描边控件 | P1 |
| 标注：马赛克 / 模糊 | 像素马赛克 + 高斯模糊 + 自动打码 | 部分 | `annotate.py:_add_mosaic`、`annotate.py:box_blur`（两遍分离箱式）已实现；无手机号/头像自动识别 | P0 |
| 标注：序号 | 点击递增，起始值与样式可调 | 已实现 | `annotate.py:NumberItem`（圆泡+尾巴，半径随线宽） | P0 |
| 标注：荧光笔 / 高亮 | 荧光笔 + 按行文本高亮 | 部分 | `annotate.py:PenItem` 半透明整段笔迹，不能按行高亮 | P1 |
| 撤销 / 重做 | 多级撤销 | 已实现 | `annotate.py:QUndoStack` + `_sync_history`（按钮随栈置灰） | P0 |
| 选区动作条 | 松手弹动作条 | 已实现 | `overlay.py:QuickBar` 六动作（标注/复制/贴图/取字/翻译/保存） | P0 |
| 标注二次编辑 | 导出前可回改任意图元 | 部分 | 文本可编辑；矩形/箭头/序号建完不可选中改写 | P1 |
| 贴图：缩放 | 滚轮缩放、拖边拖角 | 已实现 | `pin.py:wheelEvent`、`pin.py:_zone_at` | P0 |
| 贴图：透明度 / 置顶 | Ctrl+滚轮调透明度、切置顶 | 已实现 | `pin.py:set_opacity`、`pin.py:set_pinned`（右键 20–100%） | P0 |
| 贴图：鼠标穿透 | 穿透点击 | 已实现 | `pin.py:set_click_through`（右键项 + 全局热键 `Ctrl+Alt+T` 恢复） | P0 |
| 贴图栏 | 横向缩略图条 | 已实现 | `pinbar.py:PinBar`，`app.py:78/262` 已接线 | P0 |
| 贴图分组 | 分组切换 | 缺失 | 无分组数据结构 | P1 |
| 文字 / 色值贴图 | 贴文字与色值 | 缺失 | `app.py:pin_from_clipboard` 只处理图片 | P1 |
| 滚动截图 | 滚动拼接，会员自动裁剪 | 部分 | `app.py:capture_scroll` 已接入 `scroll.py:capture_scrolled` + `stitch_frames`；拼接质量未真机验收 | P0 |
| 取字（OCR） | 本地引擎 + 版面分析，结果可编辑 | 已实现 | `ocr.py:ocr_auto`（Windows / VLM / auto 三档），`result.py:ResultWindow` 可编辑、复制、翻译 | P0 |
| 翻译 | AI 翻译，支持原位替换 | 部分 | `translate.py:translate_text` 走 chat 模型；结果进结果窗，无原位替换 | P0 |
| 表格识别 | 会员，还原表格结构 | 部分 | `table.py:table_auto` / `table_to_markdown`（词框聚类，无合并单元格）；入口已接 | P2 |
| 公式识别 | 会员，LaTeX / MathML | 部分 | `formula.py:formula_auto`（VLM 直出可用，本地符号表启发式为弱兜底） | P2 |
| 录屏 | MP4 + GIF、系统声、暂停继续 | 已实现 | `record.py:Recorder`、`app.py:_toggle_pause`、`record_ui.py:RecordHUD` | P1 |
| 录制剪辑 | 录完裁剪导出 | 已实现 | `record_ui.py:RecordResultDialog`（`trim_video`），`app.py:410` 已接线 | P1 |
| 键鼠录制 | 录制并回放操作 | 缺失 | 无 `SetWindowsHookEx` / `GetAsyncKeyState` | P2 |
| 图床上传 | 上传分享、账号令牌 | 缺失 | 唯一网络调用是翻译 | P2 |
| 托盘 / 全局热键 | 托盘动作表 + 可改热键 | 部分 | `platform_win.py:HotkeyManager` 四热键（截图/贴图/取字/恢复穿透）；无任意动作绑定 | P0 |
| 设置项 | 分组设置 | 已实现 | `settings_ui.py` 四组（外观/热键/通用/API）+ OCR 引擎与视觉模型 | P1 |
| 多语言 | 8 语言包 | 部分 | `i18n.py` zh/en；`app.py` 仅 7 处 `t()`，编辑器硬编码中文 | P1 |
| 开机自启 | 启动项 | 已实现 | `startup.py:set_autostart` | P1 |
| 历史记录 | 截图/贴图历史、恢复关闭的贴图 | 缺失 | `pro_extras.py` 只枚举进程内窗口 | P2 |
| 配置持久化 | JSON 配置 | 已实现 | `config.py:load/save` | P1 |
| 截图圆角 / 阴影 | 导出可加圆角投影 | 部分 | 贴图窗口有投影；导出无圆角/阴影选项 | P1 |

## 覆盖率小结

| 状态 | 行数 | 占比 |
| :--- | ---: | ---: |
| 已实现 | 17 | 53.1% |
| 部分 | 8 | 25.0% |
| 缺失 | 7 | 21.9% |
| 合计 | 32 | 100% |

| 优先级 | 行数 | 含义 |
| :--- | ---: | :--- |
| P0 | 13 | 主链路：截图 → 标注 → 贴图 → 取字 → 翻译 |
| P1 | 12 | 重度使用立刻感到缺 |
| P2 | 7 | 会员向或长尾 |

## 超出 PixPin 的部分（复刻版自加）

| 能力 | 说明 | 证据 |
| :--- | :--- | :--- |
| OCR 引擎三档可切 | Windows OCR / 大模型视觉 / 自动回退，托盘与设置页都能切 | `ocr.py:ocr_auto`、`app.py:_set_engine` |
| 翻译与 OCR 共用一套网关配置 | `base_url` / `model` / `vision_model` / `insecure` 全在设置页 | `config.py:ApiConfig`、`settings_ui.py` |
| 自带 API 连通性测试 | 设置页「测试」按钮 | `settings_ui.py:_ApiProbe` |
| 主题双皮肤 | PixPin 深色橙 / 中性浅色，标注器与动作条跟随 | `theme.py:stylesheet`、`Editor(skin=…)` |

## 未验证项

- 滚动截图的拼接质量（重叠行检测）只在合成图上验过，没在真实长网页/聊天记录上跑。
- 表格/公式的 VLM 路径用合成图验过，真实扫描件准确率未知。
- 键鼠录制与图床在 PixPin 侧只有 DLL/配置键证据，未抓到协议。
