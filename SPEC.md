# 沪语词典单行 OCR 规格说明

## 目标 / 概述

实现一个用于“沪语词典单行截图”的 OCR 流水线，行内通常包含：

- 词条汉字（词头/词目）
- IPA 音标（含声调字母）
- 中文释义

难点在于：**IPA 声调字母（tone letters）很小、位置靠上**，通用 OCR 很容易漏掉或识别错误。本项目建议将“IPA 主体字母”与“声调字母”拆开识别：先做通用 OCR 拿到 token + bbox，再用专门的声调识别器（模板匹配/小分类器）补全声调。

## 输入

- 单行 PNG 图片（例如 `line.png`、`box_*.png`）
- 常见尺寸：约 500×40 像素（仅供参考）
- 行内大致结构：`[词条] IPA1 IPA2 ... 中文释义`

## 输出

建议输出为 JSON，既保留整行文本，也保留 token 级结构（便于调试与人工校对）：

```json
{
  "text": "知單】tsɿ˥˧꜒ tɛ˥˧꜒꜓ 聚會等活動前發的通",
  "tokens": [
    { "text": "知單】", "bbox": [x1, y1, x2, y2], "type": "chinese" },
    {
      "text": "tsɿ˥˧꜒",
      "bbox": [x1, y1, x2, y2],
      "type": "ipa",
      "ipa_base": "tsɿ",
      "tone_chao": "˥˧",
      "tone_bar": "꜒"
    },
    {
      "text": "tɛ˥˧꜒꜓",
      "bbox": [x1, y1, x2, y2],
      "type": "ipa",
      "ipa_base": "tɛ",
      "tone_chao": "˥˧",
      "tone_bar": "꜒꜓"
    },
    { "text": "聚會等活動前發的通", "bbox": [x1, y1, x2, y2], "type": "chinese" }
  ]
}
```

字段约定：

- `tone_chao`：Chao 5 级声调字母（通常是 2 个字母的组合，如 `˥˧`；在图像里常“连在一起”像一个字形）
- `tone_bar`：左竖杆/左干（left-stem tone bar）字母，**可能是 1 个或 2 个组合**（如 `꜒` 或 `꜔꜖`；两两组合在图像里也可能连成一个字形）

## 声调字母类别

### 1) Chao tone letters（5 级）

- Unicode：U+02E5 ~ U+02E9
- 字符：`˥ ˦ ˧ ˨ ˩`
- 词典里常见形式：2 字母组合（例如 `˥˧`、`˩˨` 等），且两字母在图片里可能挤在一起，视觉上更像“一个连体字形”。

可先按已观察到的组合做模板（后续再补齐）：

```python
chao_combinations = [
    "˥˧", "˧˥", "˩˨", "˨˩", "˥˩",
    "˧˩", "˨˧", "˦˧", "˧˦", "˦˥",
    "˩˧", "˧˨",
]
```

### 2) 左竖杆声调字母（left-stem tone bar，5 级）

- Unicode：U+A712 ~ U+A716
- 字符：`꜒ ꜓ ꜔ ꜕ ꜖`
- 词典里常见形式：**单个或两个组合**（例如 `꜒`、`꜔꜖`），且两字符组合在图像里也可能连成一个字形。

> 典型排列顺序：`Chao(通常两字符)` 在前，`bar(一或两字符)` 在后。

## 总体流程（推荐）

### Stage 1：通用 OCR（拿到 token + bbox）

目标：识别整行文字并切到 token 级，同时至少对 IPA token 给出 bbox。声调字母可先忽略或允许漏检，后续由 Stage 2 补齐。

可选引擎：PaddleOCR / Tesseract / EasyOCR（建议配置 IPA 相关字符白名单或自定义字典）。

输出建议：按 token 粒度返回 `text` 与 `bbox`，并标注 `type`（`chinese` / `ipa`）。

### Stage 2：声调识别（模板匹配 / 小分类器）

对每个 `ipa` token，利用版式稳定的特点，只在 token 右上方的小窗口内找声调。

1) **定义搜索窗口（经验参数，需按版式微调）**

- `token_h = y2 - y1`
- `win_x1 = x2`
- `win_x2 = x2 + 0.9 * token_h`
- `win_y1 = y1 - 0.8 * token_h`
- `win_y2 = y1 + 0.2 * token_h`

2) **预处理**

- 放大（例如 3×，`INTER_CUBIC`）
- 轻度模糊（3×3 Gaussian）
- OTSU 二值化（建议前景为白：`THRESH_BINARY_INV`）
- 中值滤波/形态学开闭运算（视噪声而定）

3) **匹配策略**

- `tone_chao`：用“2 字符组合模板”直接匹配（通常比先切分再拼更稳）
- `tone_bar`：需要支持 **1 个或 2 个字符**
  - 方案 A（省心）：把 `bar` 的 1/2 组合也当成类别，直接模板匹配
  - 方案 B（更可控）：在窗口内做连通域/候选提取，最多取 2 个候选，分别与 `꜒..꜖` 五类模板匹配后按 x 顺序拼接

Stage 2 输出建议：`tone_chao, score_chao, tone_bar, score_bar`，方便阈值过滤与人工复核。

### Stage 3：合并回写

把 Stage 2 的结果写回 token：

```text
final_text = ipa_base + tone_chao + tone_bar
```

并在整行层面拼回 `text`。

## 模板库构建

### 方法 A：从参考图片裁剪（推荐，最稳）

从 `box_*.png` 或其他页面中手工裁剪声调区域，建立模板库：

- Chao：按“组合类”（例如 `˥˧`）存模板
- Bar：同时准备单字符与常见的双字符组合（例如 `꜔꜖`）

所有模板与运行时 patch 使用同一套预处理（放大、二值化、裁紧、resize 到固定尺寸）。

### 方法 B：字体渲染生成（兜底）

如果你希望在“合成模板/渲染示例图”时复现词典里那种“两个声调字母连成一个”的效果（Chao 的 `˩˨`、bar 的 `꜔꜖` 等），建议优先使用 SIL 的 IPA 字体；它们内置了 contour tone letters / tone bar 的 OpenType 替换规则：

- Charis SIL（推荐：最常用、最省心）
- Doulos SIL（IPA 常用字体）
- Gentium / Gentium Plus（SIL）

> 注意：Pillow 默认渲染（未启用 HarfBuzz shaping）可能看不到连写；推荐使用 HarfBuzz（`hb-view` / `hb-shape`）渲染，或使用带 `raqm` 的 Pillow。

**宽度自检（Python + `hb-view`）**：连写生效时，`"˩"` 与 `"˩˨"` 的像素宽度应相等（bar 同理 `"꜔"` 与 `"꜔꜖"`）。

```python
import subprocess
from PIL import Image

FONT = "path/to/Charis-Regular.ttf"  # Charis SIL（下载后指向 .ttf 文件）

def width(text: str) -> int:
    subprocess.run(
        ["hb-view", "--font-size=80", "--margin=0", "-O", "png", "-o", "out.png", FONT, text],
        check=True,
    )
    bbox = Image.open("out.png").convert("L").getbbox()
    return 0 if bbox is None else bbox[2] - bbox[0]

print(width("˩"), width("˩˨"))
print(width("꜔"), width("꜔꜖"))
# 期望：每行两个数字相等（具体数值随字号/字体而变）
```

**连写渲染示例**（左：Charis SIL 连写；右：普通字体无连写对照）：

![tone ligature demo](tone_ligature_demo.png)

用字体生成组合模板（前提是字体/字形接近原版式）：

```python
chao = ["˥", "˦", "˧", "˨", "˩"]
bars = ["꜒", "꜓", "꜔", "꜕", "꜖"]

# 25 个 Chao 组合（也可先用子集）
chao_combos = [a + b for a in chao for b in chao]

# bar 支持 1 或 2 个字符
bar_combos = bars + [a + b for a in bars for b in bars]
```

## 实现要求

### 依赖

```text
opencv-python
numpy
pillow
# （可选，用于“方法 B”里触发 OpenType 连写/测宽）：
# harfbuzz（hb-view / hb-shape）或带 libraqm 的 Pillow
# OCR 引擎（三选一或多选）：
paddleocr
pytesseract
easyocr
```

### 关键接口（建议）

```python
def preprocess_for_matching(patch: np.ndarray, scale: int = 3) -> np.ndarray:
    """统一预处理（放大/二值化/去噪），返回适合匹配的二值图。"""

def detect_tone_for_token(
    line_gray: np.ndarray,
    token_bbox: tuple[int, int, int, int],
    chao_templates: dict[str, np.ndarray],
    bar_templates: dict[str, np.ndarray],
) -> tuple[str | None, float, str | None, float]:
    """对单个 IPA token 检测 tone_chao 与 tone_bar，并返回置信度。"""

def merge_ocr_with_tones(ocr_tokens: list[dict], tone_results: list[dict]) -> dict:
    """将声调识别结果合并回 OCR token，并生成最终整行 text。"""
```

## 置信度阈值（可调）

- `tone_chao`：`score >= 0.55` 认为可信
- `tone_bar`：`score >= 0.55` 认为可信
- 低于阈值：保留为空/标记待复核（不要硬拼错误声调）

## 测试与验收

1. 模板匹配单测：对已知模板/裁剪 patch，确保能返回正确 label
2. 集成测试：跑 `line.png`
3. 验收文本：`line.png` 期望输出应包含上面的示例输出


## 参考文件

- `ref.md`：更详细的落地思路（中文）
- `ref.py`：声调字母渲染/参考代码
- `line.png`：主测试样例
- `box_*.png`：包含多种声调组合的参考样例

## 备注

1. 声调字母很小且在 IPA 基线之上，低分辨率会显著恶化识别效果（建议先放大再二值化）。
2. Chao 两字符组合在渲染/扫描后常表现为“连体”，用“组合模板”通常更稳。
3. 左竖杆（left-stem tone bar）既可能是单字符，也可能是两字符组合，且两字符组合也可能连体；模板/后处理需显式支持。
