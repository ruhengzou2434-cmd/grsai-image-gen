# grsai-image-gen

> CLI tool for GPT Image models via grsai.ai proxy — zero dependencies, copy-and-run.  
> 通过 grsai.ai 中转站调用 GPT Image 模型的命令行工具 — 零依赖，复制即用。

<p align="center">
  <img src="assets/demo_txt2img.png" alt="demo" width="512" />
</p>

## Features / 功能特性

- **Text-to-Image & Image-to-Image** — reference images via `--image`, supports multiple references fusion  
  **文生图 & 图生图** — `--image` 传入参考图，支持多参考图融合
- **Model-aware resolution** — auto-selects best tier per model (1K for standard, 4K for VIP), blocks invalid combos  
  **模型感知分辨率** — 自动取模型最高档（普通 1K / VIP 4K），非法组合直接报错
- **7 aspect-ratio presets** + free-form `--size`, with max-edge validation  
  **7 种比例预设** + 自由尺寸，超模型上限自动拦截
- **`webHook: "-1"` mode** — no SSE streaming timeout; immediate job ID → polling loop  
  **无 SSE 超时** — 接口立即返回 job ID，走轮询获取结果
- **Batch mode** — JSONL input, thread-pool concurrency (1–10), single-task failure never aborts  
  **批量模式** — JSONL 一行一任务，线程池并发，单行失败不中断
- **Standalone result query** — `--result <job_id>` with optional `--download`  
  **独立查询接口** — `--result` 随时查状态，`--download` 下载图片
- **Zero dependencies** — pure Python stdlib (`urllib` + `argparse` + `json` + `base64` + `concurrent.futures`)  
  **零外部依赖** — 纯标准库，不装 openai / requests / pillow
- **Auto proxy detection** — reads `HTTPS_PROXY` env vars and Windows system proxy  
  **自动代理检测** — 环境变量 + Windows 系统代理
- **OpenAI-compatible** — grsai also exposes `/v1/images/generations`; works as a drop-in OpenAI endpoint  
  **OpenAI 格式兼容** — grsai 同时暴露标准 `/v1/images/generations`，可当 OpenAI 端点使用


## Agent Integration / Agent 集成

**This project is designed as a universal agent skill** — any AI coding agent that can run shell commands can use it.  
**本项目设计为通用 Agent Skill** — 任何能执行 shell 命令的 AI 编程 agent 都可以直接使用。

The core is just a single Python script with zero dependencies. The `AGENTS.md` file in the repo root tells Codex-compatible agents how to route tasks.  
核心就是单文件 Python 脚本 + 零依赖。项目根目录的 `AGENTS.md` 定义了任务路由表，Codex 兼容的 agent 可以自动识别。

### Codex

Already integrated as **imagegen skill tier 3** (grsai fallback). Install the skill:

```powershell
# In Codex, ask the skill-installer:
# "install the imagegen skill from curated list"
# Or manually copy to your skills directory:
Copy-Item grsai_image_gen.py $env:CODEX_HOME/skills/.system/imagegen/scripts/
```

Then Codex will auto-use it when `GRSAI_API_KEY` is set and built-in tools are unavailable.

### Claude Code

Add to `CLAUDE.md` as a custom slash command:

```markdown
# CLAUDE.md
## Custom Commands
- /grsai: run `python path/to/grsai_image_gen.py` with args.
  Usage: `/grsai -p "prompt" -ar 16:9 -o out.png`
  Requires: GRSAI_API_KEY env var.
```

Or use as a project MCP tool via shell command wrapper.

### Cursor

Add to `.cursorrules`:

```yaml
commands:
  grsai:
    command: python path/to/grsai_image_gen.py
    description: Generate images via grsai.ai GPT Image API
```

### Any Agent / 任意 Agent

If your agent can run terminal commands, it can use this tool immediately:
如果你的 agent 能跑终端命令，立即可用：

```bash
# Set the key once / 设一次 key
export GRSAI_API_KEY="your-key"

# Generate / 生图
python grsai_image_gen.py -p "a cat" -o cat.png

# Query result / 查结果
python grsai_image_gen.py -r <job_id>
```

No SDK, no package manager, no environment setup beyond Python 3.10+.  
不需要 SDK，不需要包管理器，Python 3.10+ 即可。

## Quick Start / 快速开始

```powershell
# 1. Set your API key / 设置 API Key
$env:GRSAI_API_KEY = "your-key"

# 2. Generate / 生图
python grsai_image_gen.py -p "a cute cat" -o cat.png
```

## Installation / 安装

**Prerequisites / 前置**

- Python 3.10+
- [grsai.ai](https://grsaiapi.com) API key → set as `GRSAI_API_KEY` environment variable

**Clone & Run / 克隆即用**

```bash
git clone https://github.com/your-username/grsai-image-gen.git
cd grsai-image-gen
# No pip install needed / 无需 pip install
```

## Usage / 使用说明

### Text-to-Image / 文生图

```powershell
# Basic / 基本
python grsai_image_gen.py -p "a serene lake at sunset" -o lake.png

# Multiple variants / 多变体
python grsai_image_gen.py -p "a cat" -n 4 -od ./cats

# With quality control / 画质控制
python grsai_image_gen.py -p "cyberpunk city" -q high -o city.png
```

### Image-to-Image / 图生图

```powershell
# Single reference / 单参考图
python grsai_image_gen.py -p "make it watercolor style" -i photo.png -o painted.png

# Multiple references fusion / 多参考图融合
python grsai_image_gen.py -p "blend these two characters" -i char_a.png -i char_b.png -o merged.png
```

### Prompt Tips / 提示词技巧

> **Anti-noise snippet** — GPT Image models often produce grainy, over-sharpened, or chaotic textures.  
> Append this to your prompt for cleaner output:  
> **消除 GPT 噪点** — GPT Image 模型常产生颗粒感、过度锐化或混乱纹理，在提示词末尾追加以下内容：

```text
clean illustration, smooth shading, soft lighting, controlled details,
minimal texture, high clarity, refined edges, smooth gradients --
no noise, grain, artifacts, high frequency detail, dirty texture,
oversharpen, blotchy, chaotic details
```

### Model & Resolution / 模型与分辨率

| Model | Max Tier | Max Edge |
|---|---|---|
| `gpt-image-2` | 1K | 1536 px |
| `gpt-image-2-vip` | 4K | 3840 px |

```powershell
# Aspect-ratio preset → auto best-tier size / 比例预设 → 自动取最高档
python grsai_image_gen.py -m gpt-image-2-vip -ar 16:9 -p "landscape"    # → 3840×2160

# Force specific tier / 手动选档
python grsai_image_gen.py -m gpt-image-2-vip -ar 1:1 -st 2K -p "portrait"  # → 2048×2048

# Invalid combo → friendly error / 非法组合 → 友好报错
python grsai_image_gen.py -m gpt-image-2 -st 2K -p "big"
# → Error: gpt-image-2 仅支持 1K，请升级到 gpt-image-2-vip

# Free-form size with validation / 自由尺寸 + 校验
python grsai_image_gen.py -m gpt-image-2-vip -s 3504x2336 -p "wide shot"  # 3:2 4K
```

**Aspect-ratio presets / 比例预设:** `1:1` `16:9` `9:16` `4:3` `3:4` `3:2` `2:3`

**Size tiers / 分辨率层级:** `auto` (default, best available) `1K` `2K` `4K`

### Batch Mode / 批量生图

```powershell
python grsai_image_gen.py --batch prompts.jsonl -od ./batch_out -c 5
```

**JSONL format / JSONL 格式:**

```jsonl
{"prompt": "a cat", "aspect_ratio": "1:1", "n": 2}
{"prompt": "a dog", "size": "2048x1152", "quality": "high"}
{"prompt": "a bird", "image": "ref.png", "size_tier": "2K"}
{"prompt": "sunset", "out": "sunset.png"}
```

Line-level fields override CLI defaults. `image` accepts string or array.  
行级字段覆盖 CLI 默认值。`image` 支持字符串或字符串数组。

Failed tasks are reported at the end; successful ones continue unaffected.  
单任务失败不中断，最终汇总打印。

### Result Query / 查询结果

```powershell
# Check task status / 查看状态
python grsai_image_gen.py -r 7-8809fd63-6b58-4ef9-adfb-568fc8dd85be

# Check + download images / 查询并下载
python grsai_image_gen.py -r 7-8809fd63-6b58-4ef9-adfb-568fc8dd85be --download
```

Output example / 输出示例:

```
  状态:     succeeded
  进度:     100%
  结果数:    1 张
    [1] https://file.example.com/xxx.png
```

## Parameter Reference / 参数参考

| Parameter | Short | Type | Default | Description |
|---|---|---|---|---|
| `--prompt` | `-p` | str | — | Prompt (required in single-task mode) / 提示词 |
| `--model` | `-m` | str | `gpt-image-2` | Model: `gpt-image-2` or `gpt-image-2-vip` |
| `--size` | `-s` | str | — | Free-form size e.g. `1024x1024` / 自由尺寸 |
| `--aspect-ratio` | `-ar` | str | — | Preset: `1:1` `16:9` `9:16` `4:3` `3:4` `3:2` `2:3` |
| `--size-tier` | `-st` | str | `auto` | Resolution tier: `1K` `2K` `4K` `auto` / 分辨率层级 |
| `--quality` | `-q` | str | API auto | Quality: `low` `medium` `high` `auto` / 画质 |
| `--n` | | int | `1` | Variants: 1–10 / 变体数 |
| `--image` | `-i` | str[] | — | Reference image path (repeatable) / 参考图路径 |
| `--output` | `-o` | str | — | Output filename (precise when n=1) / 输出文件名 |
| `--out-dir` | `-od` | str | `./output` | Output directory / 输出目录 |
| `--batch` | `-b` | str | — | JSONL batch file path / 批量文件路径 |
| `--concurrency` | `-c` | int | `3` | Batch concurrency: 1–10 / 批量并发数 |
| `--result` | `-r` | str | — | Query task result by job ID / 按 job ID 查结果 |
| `--download` | `-dl` | flag | false | Download images with `--result` / 配合 --result 下载 |
| `--api-key` | | str | env | API key (or set `GRSAI_API_KEY`) / API Key |

## Why grsai-image-gen / 项目优势

| Why | Detail |
|---|---|
| **Zero deps / 零依赖** | Pure Python stdlib. No `pip install`. Copy the script, set the key, run. |
| **No SSE timeout / 无超时** | `webHook: "-1"` tells the API to return a job ID immediately, then poll. Friendly for unstable networks and proxies. |
| **Model-smart / 模型感知** | Invalid model+tier combos are rejected with upgrade suggestions *before* consuming quota. |
| **Batch + concurrent / 批量并发** | JSONL in, thread pool out. One line fails → rest keep going. Final summary at the end. |
| **Standalone query / 独立查询** | Got a job ID from anywhere? `--result` checks status and downloads results without a generate session. |
| **OpenAI compatible / 兼容 OpenAI** | grsai exposes `/v1/images/generations`. Set `OPENAI_BASE_URL` + `OPENAI_API_KEY` and use any OpenAI SDK. |

## Limitations / 局限

- ❌ No inpainting / image editing — grsai does not provide `/v1/images/edits`  
  **不支持局部重绘/编辑** — grsai 未实现 `/v1/images/edits` 端点
- ⚠️ Depends on grsai.ai service availability / **依赖 grsai.ai 服务可用性**
- ⏳ Result image URLs expire after 2 hours / **结果图片 URL 有效期 2 小时**

## License

MIT — see [LICENSE](LICENSE).
