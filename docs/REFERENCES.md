# PixPin 复刻 · 竞品参考结论（REFERENCES）

四路调研去重合并（Flameshot/ksnip、ShareX/Greenshot、Snipaste/ScreenToGif、CleanShot/Shottr）。

## 1｜结论

按投入产出排序，最该抄的五件：**①安全像素化**——只采选区外沿 4 条 1px fringe 加权插值、内部像素不参与，固定种子加噪防条纹；现有 `_add_mosaic` 的真降采样正是它淘汰的可复原档，几十行修一个缺陷。**②单键 + 修饰键**——字母直选、Ctrl 移 1px、Shift 缩 1px、锁正交/比例，半小时活、提效最大。**③滚动三件套**——固定 band 剔除、重叠唯一性校验、三色状态 + 失败回退单帧，长图成败点，全在 `scroll.py` 闭环。**④出口抽象 + 线性动作链**——Destination 枚举 + `actions[]`，先定 schema，做出一键「存+贴+传+复制链接」。**⑤序号 + 选区后 QuickTask 弹条**——举报图刚需（PARITY:31 标 P0），弹条免进设置页。

## 2｜对照表

| 项目 | 值得借鉴的点 | 我们的决定 | 目标文件 | 来源 URL |
|---|---|---|---|---|
| 安全像素化（Flameshot） | 外沿 1px fringe 加权插值，内部不采样；固定种子+噪声防条纹 | 现在做 | `ppin/annotate.py` `_add_mosaic` | https://github.com/flameshot-org/flameshot/blob/master/src/tools/pixelate/pixelatetool.cpp |
| 序号 CircleCounter | 圆泡+指针，拖出半径才画；计数递增、字号按 textRect 递减 | 现在做 | `annotate.py` 工具表 + `_add_number` | https://github.com/flameshot-org/flameshot/blob/master/src/tools/circlecount/circlecounttool.cpp |
| 单键 / 修饰键 | 单字母直选；Ctrl 移 1px、Shift 缩 1px；锁正交/比例；Ctrl+Backspace 取消 | 现在做 | `annotate.py` `keyPressEvent` | https://github.com/flameshot-org/flameshot/blob/master/README.md |
| 选区后 QuickTask（ShareX） | 松手即弹菜单，预设替换捕获/上传链（标注→存→传→复制链接） | 现在做 | `overlay.py:186`、`app.py:164/188`、`config.py:45/66` | https://github.com/ShareX/ShareX/blob/master/ShareX/QuickTaskInfo.cs |
| Destination 抽象（Greenshot） | 剪贴板/文件/图床/命令同接口，「每次询问」或「直接发多个」 | 现在做 | 新建 `destinations.py`；`annotate.py:176` | https://github.com/greenshot/greenshot/blob/main/docs/vNext/plugins-and-destinations.md |
| 先标注后框选 + 窗口吸附 | 标注条常驻 overlay，Tab 才落框；Space 切区域/窗口，取最内层 | 现在做 | `overlay.py:58/156`、`platform_win.py` | https://github.com/greenshot/greenshot/blob/main/docs/vNext/capture-user-guide.md |
| 滚动重叠 + 回退 | 切顶部重叠再追加；无完美重叠取最佳可用；三色状态；前两帧失败即停 | 现在做 | `scroll.py` `_find_overlap`/`_append_frame` | https://github.com/ShareX/ShareX/blob/master/ShareX.ScreenCaptureLib/ScrollingCaptureManager.cs |
| 固定 header/footer band | 同 y ≥95% 像素不变且其下已滚动即判固定带，匹配剔除、只贴一次 | 现在做 | `scroll.py` 新增 `_detect_fixed_band` | https://getsharex.com/docs/scrolling-screenshot |
| 匹配歧义校验 | best 与次优差 <0.25 判歧义，退回滚轮档位估算 | 现在做 | `scroll.py` `_find_overlap` | https://github.com/ShareX/ShareX/issues/9421 |
| 外部命令 destination | `$input`/`$output` 占位、超时与退出码，stdout 为 URL 则进剪贴板 | 现在做 | 新建 `actions.py`、`settings_ui.py:210` | https://github.com/greenshot/greenshot/blob/main/docs/vNext/external-commands.md |
| OCR 出口（Greenshot） | 整图 OCR 当 destination（键 O）静默复制；选区按 T 取字 | 现在做 | `ocr.py:51`、`annotate.py:176`、`result.py` | https://github.com/greenshot/greenshot/blob/main/docs/vNext/text-recognition.md |
| 放大镜 | 选区十字 + 局部 8× 放大，顺带取色 | 现在做（补 8×/取色） | `overlay.py` `_draw_magnifier` | https://shottr.cc/ |
| 具名 Action 链（ksnip） | 捕获模式+含光标+延迟+save/copy/pin/upload 标志位，按序发射 | 以后做（先定 schema） | `config.py` `actions[]`、`app.py` | https://github.com/ksnip/ksnip/blob/master/src/gui/actions/ActionProcessor.cpp |
| 撤销模型（两者同源） | 补 Move/Resize/Properties 三类命令 | 以后做 | `annotate.py:105` | https://github.com/ksnip/kImageAnnotator/blob/master/src/annotations/undo/ |
| 标注增强：侧栏/blur/贴纸 | Space 切侧栏=工具选项+色盘+历史；滑窗盒式模糊做柔化档；贴纸独立 item | 以后做 | `annotate.py` `_build_toolbar` | https://github.com/ksnip/kImageAnnotator/blob/master/src/annotations/misc/ImageBlurrer.cpp |
| 贴图弹栈 / 穿透（Snipaste） | F3 兼作粘贴与撤销关闭（上限可配）；穿透配全局热键+无窗口全恢复；吸附默认关、Shift 生效 | 以后做 | `pin.py`、`pinbar.py`、`app.py` | https://docs.snipaste.com/wiki/ |
| 录制编辑器（ScreenToGif） | Ribbon 七页+帧列表虚拟化；体积关键在去重/减帧/覆盖延迟 | 以后做 | `record_ui.py`、`record.py` | https://github.com/NickeManarin/ScreenToGif/blob/master/Windows/Editor.xaml |
| 水印（ksnip） | 合成 opacity 0.15、可选 45°、等比缩到不超出截图 | 以后做 | `result.py` 保存前 | https://github.com/ksnip/ksnip/blob/master/src/gui/operations/WatermarkImagePreparer.cpp |
| 极简路线（Spectacle/GNOME） | 仅全屏/窗口/区域，无滚动无标注 | 不做 | — | https://apps.kde.org/spectacle/ |
| Recipes DAG（Greenshot） | trigger 与 recipe 解耦，DAG 带 fork/join/变量/审批/哈希锁定 | 不做 | — | https://github.com/greenshot/greenshot/blob/main/docs/vNext/capture-recipes.md |
| macOS 独占交互 | CleanShot/Shottr 的动效与系统级贴图 | 不做（只借功能点） | — | https://cleanshot.com/features |
| PaddleOCR 换引擎 | ShareX v22 内置 ONNX PP-OCRv6，离线多语言 | 不做 | — | https://github.com/ShareX/ShareX/blob/master/ShareX.OCR/PaddleOCREngine.cs |

## 3｜「现在做」清单

1. **fringe 像素化** — 只读选区外沿 4 条 1px 带，水平/垂直加权插值后回写，尺寸 = 选区×0.5/(block+1)；`random.Random(42)` 加正态噪声。原块参数保留，旧档称「柔化」。
2. **序号** — `_add_number` 画半径 14 圆泡 + 4 点指针 path，拖出半径才生成；落笔 `self.circle_count += 1` 存工具实例。字号从 bubble_size 递减到 QFontMetrics 宽 ≤ textRect。
3. **单键/修饰键** — `keyPressEvent` 建 `{'p':PAN,'d':DRAW,'a':ARROW,...}` 映射表；Ctrl=移 1px、Shift=缩 1px、Ctrl+Shift=对称 2px；按住 Ctrl 锁正交/1:1。
4. **QuickTask 弹条** — 松手后 `app._after_capture` 在光标处弹 QMenu，条目来自 `config.presets`；Continue 走默认链，选预设则替换 `after_capture`/`after_upload` 再跑。
5. **Destination 枚举** — 新建 `destinations.py`，`{clipboard,file,pin,upload,command}` 每项 `run(pixmap,cfg)->str|None`；`annotate.py:176` 的复制/保存只调 `dispatch`，默认项进 config。
6. **先标注后框选 + Space 切窗口** — overlay 常驻标注条，Tab 才落框；`platform_win.py` 加 `window_at(cursor)`（WindowFromPoint→GetAncestor(GA_ROOT)），Space 在区域/窗口间切。
7. **滚动回退 + 状态** — `_find_overlap` 无完美重叠取最佳分继续，`capture_scrolled` 返回 `status ∈ {green,yellow,red}`；前两帧失败即停，回退单帧并提示。
8. **固定 band** — `_detect_fixed_band(prev,cur)`：同 y 带内 ≥95% 像素不变且其下已滚动即判固定带；匹配前裁掉、成图只贴一份，半透明容差 85%。
9. **匹配歧义** — best 与次优差 <0.25 判歧义，改走 `WHEEL_DELTA×n` 估算位移，不硬拼表格重复行。
10. **外部命令** — `actions.py` 里 `subprocess.run(args, input=png, capture_output=True, timeout=60)`，替换 `$input/$output`；stdout 以 http 开头则写剪贴板。
11. **OCR 出口** — `ocr.py:51` 加 `recognize_file(path)`；工具条加 OCR 按钮走整图识别→直接复制；选区按 T 同路径，结果窗可编辑续选。

## 4｜「不做」清单

- **Spectacle / GNOME 极简路线** — KDE/GNOME shell 集成，无滚动无标注，等于砍掉核心。
- **Greenshot Recipes DAG** — JSON 带审批与哈希锁定，普通用户过重；只借 trigger 与动作分离，执行走线性链。
- **CleanShot / Shottr 交互直接照搬** — macOS 独占 API 与动画，PySide6 无对应物，只借放大镜与聚光。
- **PaddleOCR ONNX 换引擎** — `Windows.Media.Ocr` 已内建、零模型、零打包成本，换引擎只增体积。
- **横滚截图 / 浏览器 CDP 整页模式** — 前者竖滚未稳不铺，后者要调试端口另起模块，本版不做。
