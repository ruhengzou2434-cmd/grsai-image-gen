#!/usr/bin/env python3
"""grsai.ai GPT Image API 生图脚本 v2.

通过 grsai.ai 中转站调用 GPT Image 模型生图。
API Host: https://grsaiapi.com
端点: POST /v1/draw/completions (生图), POST /v1/draw/result (查结果)
模型: gpt-image-2, gpt-image-2-vip

用法:
    python grsai_image_gen.py -p "a cute cat" -o cat.png
    python grsai_image_gen.py -p "make it anime style" -i ref.png -o result.png
    python grsai_image_gen.py -m gpt-image-2-vip -ar 16:9 -p "landscape"
    python grsai_image_gen.py --batch prompts.jsonl -od ./batch_out -c 5

环境变量:
    GRSAI_API_KEY: grsai.ai 的 API key（必需）
    python grsai_image_gen.py -r <job_id>          # 查询任务结果
    python grsai_image_gen.py -r <job_id> --download # 查询并下载结果
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import base64
import concurrent.futures
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen, ProxyHandler, build_opener, install_opener
from urllib.error import URLError

# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------

API_HOST = "https://grsaiapi.com"
GENERATE_URL = f"{API_HOST}/v1/draw/completions"
RESULT_URL = f"{API_HOST}/v1/draw/result"
DEFAULT_MODEL = "gpt-image-2"
DEFAULT_SIZE = "1024x1024"
DEFAULT_OUT_DIR = "./output"

MODEL_CAPS: dict[str, dict[str, str]] = {
    "gpt-image-2":     {"tier": "1K", "max_tier": "1K"},
    "gpt-image-2-vip": {"tier": "4K", "max_tier": "4K"},
}

SIZE_TABLE: dict[str, dict[str, str]] = {
    "1:1":  {"1K": "1024x1024", "2K": "2048x2048", "4K": "2880x2880"},
    "16:9": {"1K": "1280x720",  "2K": "2048x1152", "4K": "3840x2160"},
    "9:16": {"1K": "720x1280",  "2K": "1152x2048", "4K": "2160x3840"},
    "4:3":  {"1K": "1152x864",  "2K": "2304x1728", "4K": "3264x2448"},
    "3:4":  {"1K": "864x1152",  "2K": "1728x2304", "4K": "2448x3264"},
    "3:2":  {"1K": "1536x1024", "2K": "2048x1360", "4K": "3504x2336"},
    "2:3":  {"1K": "1024x1536", "2K": "1360x2048", "4K": "2336x3504"},
}

# 普通模型 1K 档最长边
_DEFAULT_MAX_EDGE = 1536
# VIP 模型 4K 档最长边
_VIP_MAX_EDGE = 3840


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _die(msg: str, code: int = 1) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    raise SystemExit(code)


def _setup_proxy() -> None:
    """Detect system proxy and configure urllib."""
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        proxy_url = os.environ.get(var)
        if proxy_url:
            handler = ProxyHandler({"https": proxy_url, "http": proxy_url})
            install_opener(build_opener(handler))
            return
    if sys.platform == "win32":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
            enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
            if enabled:
                server, _ = winreg.QueryValueEx(key, "ProxyServer")
                if server:
                    proxy_url = f"http://{server}" if "://" not in server else server
                    handler = ProxyHandler({"https": proxy_url, "http": proxy_url})
                    install_opener(build_opener(handler))
        except Exception:
            pass


def _resolve_size(
    model: str,
    size: str | None = None,
    aspect_ratio: str | None = None,
    size_tier: str = "auto",
) -> tuple[str, list[str]]:
    """根据模型能力和参数解析最终尺寸。

    优先级: --size > --aspect-ratio + --size-tier > 默认 1024x1024.

    Returns:
        (size_str, warnings[])
    """
    caps = MODEL_CAPS.get(model, {"tier": "1K", "max_tier": "1K"})
    max_tier = caps["max_tier"]

    # 解析实际使用的 tier
    if size_tier == "auto":
        tier = max_tier
    else:
        tier = size_tier

    if tier not in ("1K", "2K", "4K"):
        _die(f"无效的 size-tier: {tier}，可选 1K/2K/4K/auto")

    all_tiers = ("1K", "2K", "4K")
    max_tier_idx = all_tiers.index(tier)
    model_max_idx = all_tiers.index(max_tier)
    if max_tier_idx > model_max_idx:
        _die(f"{model} 仅支持 {max_tier}，请升级到 gpt-image-2-vip 以获得更高分辨率")

    # 自由尺寸
    if size:
        max_edge_raw = _DEFAULT_MAX_EDGE * (all_tiers.index(tier) + 1)
        max_edge = max(max_edge_raw, _VIP_MAX_EDGE if tier == "4K" else max_edge_raw)
        parts = size.split("x")
        if len(parts) != 2:
            _die(f"无效的尺寸格式: {size}，应如 1024x1024")
        try:
            w, h = int(parts[0]), int(parts[1])
        except ValueError:
            _die(f"无效的尺寸格式: {size}，应如 1024x1024")
        if w > max_edge or h > max_edge:
            _die(
                f"尺寸 {w} 超出模型 {model} 上限 {max_edge} ({tier} 档)。"
                f"建议: 升级到 gpt-image-2-vip 或缩小尺寸"
            )
        return size, []

    # 比例预设
    if aspect_ratio:
        if aspect_ratio not in SIZE_TABLE:
            valid = ", ".join(SIZE_TABLE.keys())
            _die(f"无效的 aspect-ratio: {aspect_ratio}，可选 {valid}")
        resolved = SIZE_TABLE[aspect_ratio].get(tier)
        if not resolved:
            _die(f"{model} 不支持 {aspect_ratio} 的 {tier} 档")
        return resolved, []

    # 默认
    return DEFAULT_SIZE, []


def _make_output_paths(
    n: int,
    output: str | None,
    out_dir: str,
    job_id: str | None,
    batch_index: int | None = None,
) -> list[str]:
    """根据参数生成输出文件路径列表。

    - n==1 且 output 指定 → [output]
    - n>1 且 output 指定 → [output_stem_1.ext, output_stem_2.ext, ...]
    - 批量模式 → [out_dir/batch_{index:03d}.png]
    - 其他 → [out_dir/grsai_{job_id}_{1..n}.png]
    """
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    if batch_index is not None:
        return [str(Path(out_dir) / f"batch_{batch_index:03d}.png")]

    if output and n == 1:
        p = Path(output)
        if not p.is_absolute():
            return [str(Path(out_dir) / p)]
        return [str(p)]

    if output:
        # n > 1: 插入序号
        p = Path(output)
        stem = p.stem
        suffix = p.suffix or ".png"
        return [str(Path(out_dir) / f"{stem}_{i}{suffix}") for i in range(1, n + 1)]

    # 自动命名
    jid = job_id or "unknown"
    return [str(Path(out_dir) / f"grsai_{jid}_{i}.png") for i in range(1, n + 1)]


# ---------------------------------------------------------------------------
# generate() - 核心生图
# ---------------------------------------------------------------------------


def _poll_result(job_id: str, api_key: str, max_wait: int = 600) -> list[str]:
    """?? result ?????? URL?

    grsai result ??????:
        {"code": 0, "data": {"status": "succeeded", "results": [...]}, "msg": "success"}

    status ?? (??????):
        "running":   ??? ? ????
        "succeeded": ??   ? ?? URL ??
        "failed":    ??   ? ???????

    failure_reason ??:
        "output_moderation": ????
        "input_moderation":  ???? (??????????????)
        "error":             ???? (???)

    ??? grsai ???????
    """
    import time as _time
    deadline = _time.time() + max_wait
    delay = 3.0
    while _time.time() < deadline:
        # ---- ?? ----
        try:
            req = Request(RESULT_URL, data=json.dumps({"id": job_id}).encode("utf-8"), headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            })
            resp = urlopen(req, timeout=30)
            body = resp.read().decode("utf-8")
            raw = json.loads(body)
        except Exception as e:
            print(f"  ?????? ({e})?{delay:.0f}s ???...", file=sys.stderr)
            _time.sleep(delay)
            delay = min(delay * 1.5, 30)
            continue

        # ---- ??: result ????? {"code":0, "data":{...}} ----
        if isinstance(raw, dict) and "data" in raw:
            job_data = raw["data"]
        else:
            job_data = raw

        status = job_data.get("status", "")
        progress = job_data.get("progress", 0)
        print(f"  ????: {progress}% - {status}", file=sys.stderr)

        # ---- ?? ----
        if status == "succeeded":
            results = job_data.get("results", [])
            urls = [r["url"] for r in results if r.get("url")]
            if not urls:
                _die("????? succeeded ?????? URL")
            return urls

        # ---- ?? ----
        if status == "failed":
            reason = job_data.get("failure_reason", "")
            detail = job_data.get("error", "")
            reason_map = {
                "output_moderation": "???????????????",
                "input_moderation": "??????????????????",
                "error": f"?????{f' ({detail})' if detail else ''}????????",
            }
            readable = reason_map.get(reason, f"{reason}{f' ({detail})' if detail else ''}")
            _die(f"????: {readable}\n?grsai ????????")

        # ---- ?? 100% ????? ----
        if progress >= 100 and status != "succeeded":
            reason = job_data.get("failure_reason", "")
            detail = job_data.get("error", "")
            _die(f"?????? (progress=100%, status={status})???: {reason or detail or '??'}?grsi ????????")

        # ---- ??? ("running") ? ???? ----
        _time.sleep(delay)
        delay = min(delay * 1.5, 30)

    # ??
    _die(f"???? ({max_wait}s)??? {job_id} ??????? grsai ??: https://yh.grsai.ai")




def query_result(
    job_id: str,
    api_key: str | None = None,
    download: bool = False,
    out_dir: str = DEFAULT_OUT_DIR,
) -> dict[str, Any]:
    """查询单个任务的生成结果（单次查询，不轮询）。

    POST /v1/draw/result {"id": "xxxxx"}

    返回 data 字段内容（status / progress / results / failure_reason / error）。
    若 download=True 且 status=succeeded，自动下载图片到 out_dir。
    """
    _setup_proxy()

    if api_key is None:
        api_key = os.environ.get("GRSAI_API_KEY")
    if not api_key:
        _die("GRSAI_API_KEY 未设置；export GRSAI_API_KEY=你的key 后重试")

    if not job_id or not job_id.strip():
        _die("job_id 不能为空")

    print(f"查询任务: {job_id}", file=sys.stderr)

    try:
        req = Request(RESULT_URL, data=json.dumps({"id": job_id.strip()}).encode("utf-8"), headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        })
        resp = urlopen(req, timeout=30)
        body = resp.read().decode("utf-8")
        raw = json.loads(body)
    except URLError as e:
        _die(f"API 请求失败: {e}")
    except json.JSONDecodeError:
        _die(f"API 返回非 JSON: {body[:200]}")

    code = raw.get("code")
    msg = raw.get("msg", "")
    if code == -22:
        _die(f"任务不存在: {msg or job_id}")
    if code != 0:
        _die(f"查询失败 (code={code}): {msg or '未知错误'}")

    data = raw.get("data", raw)
    status = data.get("status", "unknown")
    progress = data.get("progress", 0)
    results = data.get("results", [])
    failure_reason = data.get("failure_reason", "")
    error_detail = data.get("error", "")

    # ---- 打印结果摘要 ----
    print(f"  ID:       {job_id}")
    print(f"  状态:     {status}")
    print(f"  进度:     {progress}%")
    if failure_reason:
        print(f"  失败原因:  {failure_reason}")
    if error_detail:
        print(f"  错误详情:  {error_detail}")
    if results:
        print(f"  结果数:    {len(results)} 张")
        for i, r in enumerate(results):
            url = r.get("url", "")
            print(f"    [{i+1}] {url}")

    # ---- 可选下载 ----
    saved: list[str] = []
    if download and status == "succeeded" and results:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        for i, r in enumerate(results):
            url = r.get("url", "")
            if not url:
                continue
            out_path = Path(out_dir) / f"grsai_{job_id}_{i+1}.png"
            print(f"  下载: {Path(out_path).name} ...", file=sys.stderr)
            try:
                img_req = Request(url, headers={
                    "User-Agent": "grsai-image-gen/2.1",
                    "Authorization": f"Bearer {api_key}",
                })
                img_resp = urlopen(img_req, timeout=120)
                img_data = img_resp.read()
                out_path.write_bytes(img_data)
                saved.append(str(out_path.resolve()))
            except Exception as e:
                print(f"  Warning: 下载失败 [{i+1}]: {e}", file=sys.stderr)
        for s in saved:
            print(f"  已保存: {s}")
    elif download and status != "succeeded":
        print(f"  跳过下载 (status={status})")

    return data

def generate(
    prompt: str,
    size: str = DEFAULT_SIZE,
    model: str = DEFAULT_MODEL,
    quality: str | None = None,
    n: int = 1,
    api_key: str | None = None,
    output: str | None = None,
    out_dir: str = DEFAULT_OUT_DIR,
    images: list[str] | None = None,
) -> list[str]:
    """?? grsai GPT Image API ??????????????

    ?? webHook: "-1" ??????? job ID????? result ???
    ?? grsai ????: https://yh.grsai.ai/zh/dashboard/documents/gpt-image
    """
    _setup_proxy()

    if api_key is None:
        api_key = os.environ.get("GRSAI_API_KEY")
    if not api_key:
        _die("GRSAI_API_KEY ????? export GRSAI_API_KEY=??key ????")

    if not 1 <= n <= 10:
        _die(f"n ??? 1-10 ?????: {n}")

    # ---- Step 1: ????? ----
    url_list: list[str] = []
    if images:
        mime_map = {".png": "image/png", ".jpg": "image/jpeg",
                     ".jpeg": "image/jpeg", ".webp": "image/webp"}
        for img_path in images:
            p = Path(img_path)
            if not p.exists():
                _die(f"???????: {img_path}")
            ext = p.suffix.lower()
            mime = mime_map.get(ext, "image/png")
            img_data = p.read_bytes()
            b64 = base64.b64encode(img_data).decode("ascii")
            url_list.append(f"data:{mime};base64,{b64}")
            print(f"  ??????: {p.name} ({len(img_data)} bytes)", file=sys.stderr)

    # ---- Step 2: ?????? (webHook: "-1" ? ???? job ID) ----
    req_data: dict[str, Any] = {
        "model": model,
        "prompt": prompt,
        "aspectRatio": size,
        "webHook": "-1",  # ???? job ID??? SSE ?
        "shutProgress": True,  # ?????? result ??????
    }
    if quality:
        req_data["quality"] = quality
    if url_list:
        req_data["urls"] = url_list

    payload = json.dumps(req_data).encode("utf-8")
    req = Request(GENERATE_URL, data=payload, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    })

    print(f"????: {prompt[:60]}...", file=sys.stderr)
    start_time = time.time()

    try:
        resp = urlopen(req, timeout=60)
        body = resp.read().decode("utf-8")
    except URLError as e:
        _die(f"API ????: {e}")

    # ---- Step 3: ????? job ID ----
    # ????: {"code": 0, "data": {"id": "..."}, "msg": "success"}
    init_resp = json.loads(body)
    if init_resp.get("code") != 0:
        _die(f"????: {init_resp.get('msg', '????')}")

    job_data_init = init_resp.get("data", init_resp)
    job_id = job_data_init.get("id")
    if not job_id:
        _die("?????????? ID")
    print(f"  ?????: {job_id}", file=sys.stderr)

    # ---- Step 4: ?? result ?? ----
    image_urls = _poll_result(job_id, api_key, max_wait=900)
    if not image_urls:
        _die("??????????? URL???? grsai ???")

    elapsed = time.time() - start_time
    print(f"??????? {elapsed:.1f}s?? {len(image_urls)} ?", file=sys.stderr)

    # ---- Step 5: ???? ----
    output_paths = _make_output_paths(
        n=n, output=output, out_dir=out_dir, job_id=job_id
    )
    saved: list[str] = []

    for idx, img_url in enumerate(image_urls):
        out = output_paths[idx] if idx < len(output_paths) else str(
            Path(out_dir) / f"grsai_{job_id}_extra_{idx+1}.png"
        )
        print(f"????: {Path(out).name} ...", file=sys.stderr)
        img_req = Request(img_url, headers={
            "User-Agent": "grsai-image-gen/2.1",
            "Authorization": f"Bearer {api_key}",
        })
        try:
            img_resp = urlopen(img_req, timeout=120)
        except URLError as e:
            print(f"  Warning: ??????: {e}", file=sys.stderr)
            continue
        img_data = img_resp.read()
        Path(out).write_bytes(img_data)
        saved.append(str(Path(out).resolve()))

    for s in saved:
        print(f"?????: {s}", file=sys.stderr)

    if not saved:
        _die("????????")

    return saved


def batch_generate(
    batch_file: str,
    out_dir: str = DEFAULT_OUT_DIR,
    concurrency: int = 3,
    api_key: str | None = None,
) -> list[str]:
    """从 JSONL 文件批量生图。

    JSONL 每行字段:
        prompt (必需), model, size, quality, n, aspect_ratio,
        size_tier, image (str|list[str]), out (输出文件名)

    Args:
        batch_file: JSONL 文件路径
        out_dir: 输出目录
        concurrency: 并发数 1-10
        api_key: API key

    Returns:
        所有成功生成的图片路径列表
    """
    if not Path(batch_file).exists():
        _die(f"批量文件不存在: {batch_file}")

    if not 1 <= concurrency <= 10:
        _die(f"concurrency 必须在 1-10 之间，当前: {concurrency}")

    if api_key is None:
        api_key = os.environ.get("GRSAI_API_KEY")
    if not api_key:
        _die("GRSAI_API_KEY 未设置。")

    # 读取 JSONL
    tasks: list[dict[str, Any]] = []
    with open(batch_file, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                task = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"  Warning: 第 {line_no} 行 JSON 解析失败: {e}", file=sys.stderr)
                continue
            if "prompt" not in task:
                print(f"  Warning: 第 {line_no} 行缺少 prompt 字段，跳过", file=sys.stderr)
                continue
            task["_line_no"] = line_no
            tasks.append(task)

    if not tasks:
        _die("批量文件中没有有效任务")

    print(f"批量模式: {len(tasks)} 个任务，并发数 {concurrency}", file=sys.stderr)

    results: list[str] = []
    errors: list[tuple[int, str]] = []

    def _run_one(idx: int, task: dict[str, Any]) -> list[str]:
        model = task.get("model", DEFAULT_MODEL)
        aspect_ratio = task.get("aspect_ratio")
        size_tier = task.get("size_tier", "auto")
        size = task.get("size")
        resolved_size, _ = _resolve_size(
            model=model, size=size, aspect_ratio=aspect_ratio, size_tier=size_tier
        )
        output_name = task.get("out")
        images = task.get("image")
        if isinstance(images, str):
            images = [images]
        return generate(
            prompt=task["prompt"],
            size=resolved_size,
            model=model,
            quality=task.get("quality"),
            n=task.get("n", 1),
            api_key=api_key,
            output=output_name if output_name else None,
            out_dir=out_dir,
            images=images,
        )

    Path(out_dir).mkdir(parents=True, exist_ok=True)

    # 单任务顺序执行（保持输出序号一致）
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as executor:
        future_map: dict[concurrent.futures.Future[list[str]], int] = {}
        for idx, task in enumerate(tasks):
            future = executor.submit(_run_one, idx, task)
            future_map[future] = task["_line_no"]

        for future in concurrent.futures.as_completed(future_map):
            line_no = future_map[future]
            try:
                files = future.result()
                results.extend(files)
                print(f"  [OK] 第 {line_no} 行 → {len(files)} 张", file=sys.stderr)
            except SystemExit:
                errors.append((line_no, "任务失败"))
                print(f"  [FAIL] 第 {line_no} 行", file=sys.stderr)
            except Exception as e:
                errors.append((line_no, str(e)))
                print(f"  [FAIL] 第 {line_no} 行: {e}", file=sys.stderr)

    # 汇总
    print(f"\n批量完成: {len(results)} 张成功, {len(errors)} 个失败", file=sys.stderr)
    if errors:
        print("失败任务:", file=sys.stderr)
        for line_no, msg in errors:
            print(f"  第 {line_no} 行: {msg}", file=sys.stderr)

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="grsai.ai GPT Image API 生图工具 v2"
    )
    parser.add_argument("--prompt", "-p", help="生图提示词（单任务模式必需）")
    parser.add_argument("--size", "-s", default=None,
                        help="图片尺寸 (自由尺寸，如 1024x1024)")
    parser.add_argument("--aspect-ratio", "-ar", default=None,
                        choices=list(SIZE_TABLE.keys()),
                        help=f"比例预设: {', '.join(SIZE_TABLE.keys())}")
    parser.add_argument("--size-tier", "-st", default="auto",
                        choices=["auto", "1K", "2K", "4K"],
                        help="分辨率层级 (默认: auto，取模型最高档)")
    parser.add_argument("--model", "-m", default=DEFAULT_MODEL,
                        help=f"模型名称 (默认: {DEFAULT_MODEL})")
    parser.add_argument("--quality", "-q", default=None,
                        choices=["low", "medium", "high", "auto"],
                        help="画质 (默认不传，API 端 auto)")
    parser.add_argument("--n", type=int, default=1,
                        help="生成变体数 1-10 (默认: 1)")
    parser.add_argument("--output", "-o", default=None,
                        help="输出文件路径 (仅 n==1 时精确生效)")
    parser.add_argument("--out-dir", "-od", default=DEFAULT_OUT_DIR,
                        help=f"输出目录 (默认: {DEFAULT_OUT_DIR})")
    parser.add_argument("--image", "-i", action="append", default=None,
                        help="参考图片路径，可多次指定 (图生图)")
    parser.add_argument("--batch", "-b", default=None,
                        help="JSONL 批量文件路径")
    parser.add_argument("--concurrency", "-c", type=int, default=3,
                        help="批量并发数 1-10 (默认: 3)")
    parser.add_argument("--api-key", default=None,
                        help="API key (也可通过环境变量 GRSAI_API_KEY 设置)")
    parser.add_argument("--result", "-r", default=None,
                        help="查询任务结果（传入 job_id）")
    parser.add_argument("--download", "-dl", action="store_true", default=False,
                        help="配合 --result 使用，下载结果图片")

    args = parser.parse_args()


    # 获取结果模式
    if args.result:
        data = query_result(
            job_id=args.result,
            api_key=args.api_key,
            download=args.download,
            out_dir=args.out_dir,
        )
        return
    # 批量模式
    if args.batch:
        results = batch_generate(
            batch_file=args.batch,
            out_dir=args.out_dir,
            concurrency=args.concurrency,
            api_key=args.api_key,
        )
        for r in results:
            print(r)
        return

    # 单任务模式
    if not args.prompt:
        parser.error("--prompt 必需（或使用 --batch 批量模式）")

    resolved_size, warnings = _resolve_size(
        model=args.model,
        size=args.size,
        aspect_ratio=args.aspect_ratio,
        size_tier=args.size_tier,
    )
    for w in warnings:
        print(f"Warning: {w}", file=sys.stderr)

    results = generate(
        prompt=args.prompt,
        size=resolved_size,
        model=args.model,
        quality=args.quality,
        n=args.n,
        api_key=args.api_key,
        output=args.output,
        out_dir=args.out_dir,
        images=args.image,
    )
    for r in results:
        print(r)


if __name__ == "__main__":
    main()
