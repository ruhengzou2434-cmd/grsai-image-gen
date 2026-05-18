# grsai-image-gen 项目规范

## 项目结构

```
imagegen-grsai/
├── AGENTS.md          # 本文件，项目规范
├── README.md          # 使用说明
├── grsai_image_gen.py # 主脚本，纯标准库，零外部依赖
├── output/            # 生成图片输出目录（gitignore）
└── tmp/               # 临时文件（gitignore）
```

## 任务路由

| 任务 | 入口 |
|---|---|
| 文生图 | `python grsai_image_gen.py --prompt "..."` |
| 图生图 | `python grsai_image_gen.py --prompt "..." --image ref.png` |
| 批量生图 | `python grsai_image_gen.py --batch prompts.jsonl` |
| 查询结果 | `python grsai_image_gen.py --result <job_id>` |
| 查询+下载 | `python grsai_image_gen.py --result <job_id> --download` |
| 查看帮助 | `python grsai_image_gen.py --help` |

## 环境要求

- Python 3.10+
- 环境变量 `GRSAI_API_KEY` 必须设置
- 无需安装任何第三方包（纯标准库）

## 验证命令

```powershell
python grsai_image_gen.py --help
```

## 约束

- `grsai_image_gen.py` 不依赖 imagegen skill，是完全独立的脚本
- 不要引入第三方依赖，保持纯标准库
- 密钥不进代码、不进 commit、不进日志
- 生成的图片进 `output/`，临时文件进 `tmp/`
