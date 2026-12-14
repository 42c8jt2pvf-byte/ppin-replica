# PARITY — ppin 与 PixPin 的功能差距矩阵

> 口径：只回答「PixPin 有、ppin 有没有、差在哪一行」。
> 快照：2026-12-14 20:48，对标 PixPin 3.7.4.5（本机安装）。
> 行号由 `_tmp/pixpin-replica-lanes/parity/sync_evidence.py` 的锚点算出；源码仍在并行改动，过期就重跑 `sync_evidence.py` 再对数。

## 证据来源

| 编号 | 来源 | 取到的内容 |
| :--- | :--- | :--- |
| E1 | `projects/pixpin-replica/ppin/*.py` | 24 个模块的实际实现与行号 |
| E2 | `C:\Users\16891\AppData\Local\Programs\PixPin\`（3.7.4.5） | 模块 DLL 名、`language/*.qm`、`model/*.onnx`、`plugins/mediaservice` |
| E3 | `%LOCALAPPDATA%\PixPin\Config\PixPinConfig.json` | 用户实际改过的功能键：动作、标注、录制、自启、翻译 |
| E4 | `%LOCALAPPDATA%\PixPin\pixpin.log`（356 KB，2026-12-14） | 运行期模块：`PixOcrRunner`、`UiRegionDetectorThreadWarp`、`PixPinAction`、`ScreenShotView`、`ShotInfoBar` |
| E5 | pixpin.com/zh-hans/features/* 与 docs/* | 公开功能页与设置页分组（经检索摘要取得，非直连抓取） |

「证据」列一律落到 `文件:行`；整个能力不存在时，写缺失原因 + 对标侧线索。
优先级口径：**P0** = 第一次用就会撞上，或已实现但属主链路必须守住；**P1** = 重度使用立刻缺；**P2** = 会员向 / 长尾。

## 差距矩阵

| 功能 | PixPin 行为 | 复刻现状 | 证据 | 优先级 |
| :--- | :--- | :--- | :--- | :--- |
| 框选截图（矩形） | `Alt+Q` 起，冻结全屏、拖框、方向键微调、Enter 完成 | 已实现 | `overlay.py:11`（SelectionOverlay）、`capture.py:52`（grab_screen）、`app.py:164` | P0 |
| 选区模式扩展 | 矩形/自由/多边形/多窗口；`UiRegionDetector` 自动框住窗口与按钮 | 缺失 | `overlay.py:17` 只有 QRect 拖拽，无 UI 元素探测；对标 `UiRegionDetector.dll` 与 `UiRegionDetectorThreadWarp` 日志（E2/E4） | P1 |
| 放大镜 + 取色 | 放大镜跟随光标，含像素坐标与十六进制色值 | 已实现 | `overlay.py:86`（108 px / 4×、`#RRGGBB` 标签）；对标 `PixColorPalette.dll` | P0 |
| 标注：矩形 / 椭圆 | 13 种标注工具里的基础形状 | 已实现 | `annotate.py:185` 工具表；`ShapeItem` 走 `drawRect` / `drawEllipse` | P0 |
| 标注：箭头 | 直线与折线箭头，折点可拖 | 部分 | `annotate.py:23` ArrowItem 只画一条 `drawLine` + 两条箭头边，没有折点数据结构 | P0 |
| 标注：文字 | 字号、粗体、描边可调，可二次编辑 | 部分 | `annotate.py:20` 固定 14 pt 字面量，无字号/描边控件；对标 config 有 `MarkBar.Text.Blod` 与 `Outline`（E3） | P1 |
| 标注：马赛克 | 像素马赛克 + 高斯模糊 + 手机号/头像自动打码 | 部分 | `annotate.py:339` 只有像素化（缩小再放大），无模糊、无自动打码 | P0 |
| 标注：序号 | 点击递增编号，起始值与样式可调 | 缺失 | `annotate.py:185` 的 7 项工具里没有 number；对标 features/annotate 明示「加序号」 | P0 |
| 标注：高亮 / 荧光笔 | 荧光笔 + 文本高亮两种语义 | 部分 | `annotate.py:185` 的 `marker` 用半透明 `PenItem` 整段划，不能按行高亮文本 | P1 |
| 标注：撤销 / 重做 | 多级撤销，可回到任意步 | 已实现 | `annotate.py:171` QUndoStack + `AddCommand`，`Ctrl+Z` / `Ctrl+Y` 已绑 | P0 |
| 标注条位置与二次编辑 | 工具条贴选区下沿浮动；导出前可回改 | 部分 | `annotate.py:181` 只按皮肤切 Bottom/Top 工具条，不跟选区走；`render_image` 后不可回编辑 | P1 |
| 贴图：缩放 | 滚轮缩放、拖边拖角改尺寸 | 已实现 | `pin.py:200` wheelEvent；`_zone_at` 返回 `r`/`b`/`br` 三种拖拽区 | P0 |
| 贴图：透明度 / 置顶 | `Ctrl+滚轮` 调透明度；可切置顶 | 已实现 | `pin.py:303` set_opacity、`pin.py:287` set_pinned，右键菜单有 20–100% 五档 | P0 |
| 贴图栏 | 横向缩略图条，点选提最前、右键关掉 | 部分 | `pinbar.py:105` PinBar 已写完（缩略图 120 px + 事件过滤器），但 `app.py` 没有 import 它，用户看不到 | P0 |
| 贴图分组 / 鼠标穿透 / 文字贴图 | 分组切换、穿透点击、贴文字与色值 | 缺失 | 全包无 `TransparentForMouseEvents`；`app.py:201` 只接剪贴板图片，非图片直接提示；对标 `Action.Switch pin group`（E3） | P1 |
| 长截图 | 滚动截图自动拼接，会员可自动裁剪 | 部分 | `scroll.py:325` capture_scrolled + `scroll.py:312` stitch_frames 已实现（滚轮推进 + 重叠行检测），但无任何入口调用它 | P0 |
| 取字（OCR） | 本地引擎 + 版面/段落分析，结果窗可编辑 | 部分 | `ocr.py:51` 走 `Windows.Media.Ocr` 只出纯文本；词框层已有 `table.py:163` ocr_words，但结果窗 `result.py:9` 仍只吃字符串；对标 `PixOcrRunner` 日志含 `layoutRecUs` 与 `model/paragraph_recognition.onnx` | P0 |
| 翻译 | `Ctrl+Q` AI 翻译，支持原位替换 | 部分 | `translate.py:15` / `translate.py:21` 走 OpenAI 兼容 `/chat/completions`，必须自备 key；结果只追加到文本框，无原位替换 | P0 |
| 表格识别 | 会员功能，还原表格结构 | 部分 | `table.py:266` table_grid（按 y 聚类行、x 空隙切列）+ `table.py:312` table_to_markdown 已实现，纯启发式、无合并单元格，且未接 UI | P2 |
| 公式识别 | 会员功能，输出 LaTeX / MathML | 部分 | `formula.py:190` formula_to_latex + `formula.py:165` latex_from_text 已实现（OCR 文本 + 符号表 + 分式启发），无真实版面理解，未接 UI | P2 |
| 录屏 | 区域录制，MP4 + GIF，系统声，可暂停继续 | 已实现 | `record.py:194` Recorder（分段拼 mp4）、`record.py:361` 音频协商（dshow 回环）、`record.py:130` to_gif、`app.py:299` 入口 | P1 |
| 录制剪辑 | 会员功能，录完裁剪/导出 | 部分 | `record.py:101` trim_video + `to_gif` 有，`record_ui.py:231` RecordResultDialog 也有裁剪按钮，但没接进 Controller，只能靠命令行调用 | P1 |
| 键鼠录制 | 录制鼠标键盘操作并可回放 | 缺失 | 全包无 `SetWindowsHookEx` / `GetAsyncKeyState`；对标 `PixKeyMouse.dll`（E2） | P2 |
| 图床上传 | 截图上传/分享，账号令牌 + 网络模块 | 缺失 | 全包唯一网络调用是 `translate.py:30`；对标 `PixNetwork.dll`、`PixDownload.dll`、`AccessTokenManage` 与 `stat2.pixpin.cn` 上报（E2/E4） | P2 |
| 托盘 / 全局热键 | 托盘动作表 + 可改写的内置快捷键 | 部分 | `platform_win.py:63` RegisterHotKey、`platform_win.py:86` HotkeyManager 可用，设置页有 `HotkeyEdit` 捕获按键，但动作只有 3 个（截图/贴图/取字） | P0 |
| 设置项 | 分组设置：截图/标注/贴图/快捷键/识别/翻译/录制/系统 | 已实现 | `settings_ui.py:245` 起四个分组建好（外观/热键/通用/API），含主题、语言、自启、按键捕获 | P1 |
| 多语言 | 8 种语言包，可跟随系统 | 部分 | `i18n.py:16` 只有 `zh` / `en` 两套词条，`i18n.py:141` tr 已可用；但只有设置页接了 tr，托盘与编辑器仍是硬编码中文 | P1 |
| 开机自启 | 系统设置项，写启动项 | 已实现 | `startup.py:82` set_autostart 只动 `HKCU\...\Run` 下的 `PPinReplica` 一个值，设置页已有勾选框 | P1 |
| 历史记录 | 截图复制历史、贴图历史、恢复上次关闭的贴图 | 缺失 | `pro_extras.py:10` 只枚举进程内可见窗口，退出即丢；对标 `Data/*.meta` + `PinWindowd.sqlite` 与 `Action.Restore last closed`（E3） | P2 |
| 配置持久化 | JSON 配置，缺字段补默认 | 已实现 | `config.py:45` load、`config.py:66` save 到 `%APPDATA%/<app>/config.json` | P1 |
| 截图圆角 / 阴影 | 截完可加圆角与投影 | 部分 | `pin.py:3` 贴图窗口有六层叠出来的投影与 1 px 边框，但截图导出无圆角/阴影选项，`config.py:36` 的 `pin_shadow` 仍是没人读的死字段 | P1 |

## 覆盖率小结

| 状态 | 行数 | 占比 |
| :--- | ---: | ---: |
| 已实现 | 10 | 32.3% |
| 部分 | 15 | 48.4% |
| 缺失 | 6 | 19.4% |
| 合计 | 31 | 100% |

| 优先级 | 行数 | 含义 |
| :--- | ---: | :--- |
| P0 | 14 | 主链路：截图 → 标注 → 贴图 → 取字 → 翻译 |
| P1 | 12 | 重度使用立刻感到缺 |
| P2 | 5 | 会员向或长尾能力 |

**比「缺什么」更要紧的是「写完了没接上」**：`pinbar.py`、`scroll.py`、`record_ui.py`、`table.py`、`formula.py` 五个模块都已落地并各自带自检脚本，但 `app.py` 一个都没 import（只有 `formula.py` 依赖了 `table.py`）。这五块合计 58 633 字节，占 `ppin/` 全部源码 178 405 字节的 32.9%，用户侧收益却是 0。接线成本远低于重写。

## 未验证项

- **图床上传**与**键鼠录制**只有 DLL 与配置键支撑，官方功能页未能直连抓取（本会话 `web_fetch` 不可用，只拿到检索摘要），「PixPin 行为」列按最小可证描述写，不外推。
- PixPin 的 13 种标注工具未逐项核对，本表只覆盖 ppin 有对应物的 6 类 + 明确缺失的序号。
- 表格 / 公式 / 录制剪辑标为会员，会员开关与免费额度未验证。
- 五个未接线模块的 GUI 行为未做鼠标级验收，只读了代码与它们各自的自检脚本；`table.py` / `formula.py` 的识别准确率未用真实表格与公式样本跑过。

## 下一步 5 条

1. **P0** 把五个写完没人调用的模块接进 Controller：PinBar 随贴图增删、长截图入口挂选区完成信号、RecordResultDialog 挂录屏结束、表格/公式加进结果窗的识别模式 → `ppin/app.py`。
2. **P0** 标注补「序号（自动递增）」与「高斯模糊」，工具表加两项并各配一个 QGraphicsItem → `ppin/annotate.py`，图标补 `number` / `blur` → `ppin/icons.py`。
3. **P0** 箭头扩成可拖折点的折线箭头，文字加字号/描边控件 → `ppin/annotate.py`。
4. **P1** 多语言铺满托盘、编辑器、结果窗，并把 `language` 正式声明进 `Config`（现在靠 `setattr` 打补丁） → `ppin/i18n.py`、`ppin/config.py`。
5. **P1** 贴图补鼠标穿透、文字/色值贴图，截图复制历史落盘 → `ppin/pin.py`、`ppin/pro_extras.py`。

---

## 更新（2026-12-14 22:10）

对标 Flameshot / ShareX / Snipaste 后，本轮把三项 P0/P1 从「缺失」补成「已实现」：

| 功能 | 现状 | 证据 |
| :--- | :--- | :--- |
| 序号标注 | 已实现，圆泡 + 尾巴 + 自动递增，颜色/半径跟工具设置 | `ppin/annotate.py:49` `NumberItem`、`:368` 落点、工具条 `:245` |
| 模糊（真模糊，非马赛克） | 已实现，可分离箱式模糊两遍近似高斯，覆盖区域不可逆 | `ppin/annotate.py:24` `box_blur`、`:431` `_add_blur` |
| 选区后动作条 | 已实现，松手弹「标注/复制/贴图/取字/翻译/保存」，Enter 直达标注 | `ppin/overlay.py:21` `QuickBar`、`:218` `_show_bar` |
| 贴图鼠标穿透 | 已实现，右键菜单开关 + `Ctrl+Alt+T` 一键恢复全部穿透贴图 | `ppin/pin.py:318`、`ppin/app.py:140` |

仍未做：贴图分组与贴文字、Destination/动作链、OCR destination、键鼠录制、图床、历史记录。
