# Typography Collage Studio

中文复古文字拼贴海报设计工具。本地运行的 Web 应用：Python 负责字体度量、智能排版、高清渲染与色彩管理，浏览器只负责交互和按坐标绘制。

给一段中文文案，它按预设风格排成一张复古拼贴海报。画布上可以直接改字、拖动、锁定、反复重新生成，最后导出屏幕用图或印刷文件。

## 界面

![主界面](docs/screenshots/app.png)

左边管文字，中间是画布，右边是属性和图层。顶部一行是新建 / 打开 / 保存、撤销重做、重新生成、换一批和导出。

## 排版效果

同一批文案、不同预设和种子，出来的排法完全不同。下面三张都是程序排的，没有手工调过位置：

![不规则拼贴](docs/screenshots/poster-collage.png)

![密集报纸风](docs/screenshots/poster-newspaper.png)

![大标题冲击](docs/screenshots/poster-headline.png)

## 启动

双击 `start.bat`。仓库里已经带上构建好的 `web/`，所以**克隆后不需要 Node**；脚本会自动建虚拟环境并装 Python 依赖（首次启动需要几分钟），然后打开 http://127.0.0.1:8765 。

需要 Python 3.11+ 并勾选“Add Python to PATH”。如果双击后窗口一闪而过，先在该目录打开终端执行 `python --version` 确认 Python 可用。

手动启动：

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..
.venv\Scripts\python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

改前端时需要开发模式：

```bash
cd frontend && npm run dev      # 5173，自动代理 /api 到 8765
```

## 基本用法

1. 左侧「文字」粘贴多行文案，每行生成一个独立对象；也可以导入 TXT 或直接往窗口里拖 txt 文件。
2. 「排版」选预设并生成。同样的文字 + 预设 + 种子得到同一套排版；「重新生成」会换一个种子，锁定住的对象不会被挪动。
3. 画布上点选文字，右侧改字体、字号、颜色、角度、字距行距；双击可直接改字。
4. 满意的对象在右侧勾选锁定（可按位置/字体/颜色/字号/角度分别锁），再生成只重排其余部分。
5. 「导出」出 PNG / JPG / SVG，印刷交付用 TIFF / PDF。
6. 想换一批文案时用「清空画布」（点两次确认），清空后 Ctrl+Z 可以整批撤回。

## 功能范围

- **排版**：区域规划、碰撞感知放置、视觉评分、多候选择优；横排、竖排、竖排标点转向、英文数字横置；缺字逐字回退到其他中文字体。
- **预设**：密集报纸、大标题、不规则拼贴、复古海报、超密集、均衡六套，各自有字号混合、配色权重、倾斜概率和竖排比例。
- **编辑**：画布直接选中、拖动、旋转、缩放、框选、双击改字；图层排序、显隐、锁定；撤销 / 重做；`.tcs` 项目保存与自动保存、历史方案快照。
- **质感**：纸张颗粒、噪点、污渍、划痕、磨损、墨迹缺失、印刷颗粒、套印错位。
- **色彩**：RGB / CMYK 双值并存，ICC 软打样，出血与裁切线。
- **导出**：PNG / JPG / SVG / TIFF / PDF，导出前检查会列出缺字、越界和色彩问题。

不提供 PSD 导出，也不做 Photoshop 兼容。

## 设计上的两条硬约束

**排版真值只在后端。** 每个字符的坐标、基线、advance 都由 FreeType 量出来，写进项目对象，前端 SVG 只按这些数字画。浏览器从不用 `measureText` 参与排版，所以屏幕预览和 6000×2400 的导出不会错位。

**文字只由真实字体绘制。** 缺字会逐字回退到其他中文字体，并在导出前检查里列出来，不会出现方框或改字。

## 目录

```
backend/
  api/         HTTP 接口
  core/        数据模型与路径配置
  fonts/       字体扫描缓存、cmap 缺字检测、逐字排版器
  layout/      区域规划、碰撞放置、视觉评分、预设与色板
  renderer/    Pillow 高清渲染、SVG 生成
  effects/     纸张颗粒、污渍、磨损
  color/       RGB/CMYK 转换、ICC 管理
  exporters/   PNG/JPG/SVG/TIFF/PDF 与导出前检查
  projects/    .tcs 项目读写、自动保存、历史方案
frontend/      Vue 3 + TS + Pinia + Vite
projects/      项目文件（运行时生成）
exports/       导出结果（运行时生成）
data/cache/    字体缓存、自动保存、历史快照（运行时生成）
scripts/       自检与调试脚本
```

`data/`、`projects/`、`exports/`、`web/` 都不入库，首次运行自动建立。

## 色彩

CMYK 模式下，对象里同时存 RGB 与 CMYK，`color.mode` 指明哪一侧是权威值，避免反复转换漂移。

本机若没有 CMYK ICC，TIFF/PDF 会退化成近似换算并在导出前检查里报错提示——印厂给了 `.icc` 就放进 `data/icc/`，刷新后即可选用。

PDF 默认整页 CMYK 栅格，和 TIFF 是同一套观感，做旧、磨损、颗粒全保留；需要矢量文字时在导出对话框里切换。

## 自检

```bash
.venv\Scripts\python scripts\smoke_test.py      # 字体→排版→渲染→五格式导出→项目存取
.venv\Scripts\python scripts\acceptance.py      # 需求验收：准确/缺字/差异/遮挡/编辑/锁定/恢复/CMYK/PDF
.venv\Scripts\python scripts\ui_test.py         # 无头浏览器跑一遍界面交互并截图
.venv\Scripts\python scripts\ui_check.py        # 清空画布、锁定后重新生成等流程检查
.venv\Scripts\python scripts\make_shots.py      # 重新生成 README 里的成品图
.venv\Scripts\python scripts\shot_ui.py         # 截主界面图（需先启动服务）
```

## 环境

Python 3.11+、Node 18+、Windows / macOS / Linux。字体取自系统字体目录，中文排版效果取决于本机装了什么字。
