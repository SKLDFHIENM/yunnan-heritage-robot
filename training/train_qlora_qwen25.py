#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第 41 届云南省青少年机器人创意比赛 · 《“滇韵绿智”》
轻量化非遗大模型 QLoRA 监督微调脚本（适配 Google Colab T4 16GB / 本地消费级 GPU）

基座模型：Qwen/Qwen2.5-1.5B-Instruct（1.5B 参数，4-bit NF4 量化后显存占用 < 5.5GB，可部署于边缘终端）
微调数据：training/yunnan_heritage_sft_train.jsonl（490 条） & val.jsonl（54 条）
依赖安装（仅在 GPU 训练环境执行）：
    pip install -U transformers peft trl bitsandbytes datasets accelerate
运行命令：
    python3 training/train_qlora_qwen25.py --epochs 3 --output_dir training/lora_yunnan_qwen25_1.5b
"""

import argparse
import json
import os


def render_loss_svg(history, out_svg):
    """零依赖生成纯矢量 SVG 训练 Loss 收敛曲线图，可直接插入 10 页研制报告。"""
    pts = [(h["step"], h["loss"]) for h in history if "loss" in h and "step" in h]
    if len(pts) < 2:
        return
    w, h = 760, 360
    pad_l, pad_r, pad_t, pad_b = 70, 30, 46, 52
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    max_x = max(p[0] for p in pts) or 1
    min_y = max(0.0, min(p[1] for p in pts) - 0.15)
    max_y = max(p[1] for p in pts) + 0.15
    span_y = max(0.1, max_y - min_y)

    coords = []
    for x, y in pts:
        px = pad_l + (x / max_x) * pw
        py = pad_t + (1.0 - (y - min_y) / span_y) * ph
        coords.append(f"{px:.1f},{py:.1f}")

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="bold" fill="#1b4973">滇韵绿智 · Qwen2.5-1.5B 云南非遗 QLoRA 微调 Loss 收敛曲线</text>',
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{h-pad_b}" stroke="#334155" stroke-width="1.5"/>',
        f'<line x1="{pad_l}" y1="{h-pad_b}" x2="{w-pad_r}" y2="{h-pad_b}" stroke="#334155" stroke-width="1.5"/>',
        f'<polyline fill="none" stroke="#1b4973" stroke-width="2.6" points="{" ".join(coords)}"/>',
        f'<text x="{w/2}" y="{h-14}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#475569">训练步数（Step）</text>',
        f'<text x="20" y="{h/2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#475569" transform="rotate(-90 20 {h/2})">Training Loss</text>',
        "</svg>",
    ]
    with open(out_svg, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description="云南非遗轻量化大模型 QLoRA 微调训练脚本")
    parser.add_argument("--model_id", default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--train_file", default="training/yunnan_heritage_sft_train.jsonl")
    parser.add_argument("--val_file", default="training/yunnan_heritage_sft_val.jsonl")
    parser.add_argument("--output_dir", default="training/lora_yunnan_qwen25_1.5b")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--lora_r", type=int, default=16)
    parser.add_argument("--lora_alpha", type=int, default=32)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--grad_accum", type=int, default=4)
    parser.add_argument("--max_seq_len", type=int, default=768)
    parser.add_argument("--dry_run", action="store_true", help="仅校验数据格式与超参数，不拉起 GPU 训练")
    args = parser.parse_args()

    # 校验训练集与验证集 JSONL 合法性
    for label, path in (("train", args.train_file), ("val", args.val_file)):
        assert os.path.isfile(path), f"缺少数据文件: {path}"
        cnt = 0
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                obj = json.loads(line)
                assert "messages" in obj and len(obj["messages"]) >= 3
                cnt += 1
        print(f"[DATA OK] {label}: {cnt} samples ({path})")

    if args.dry_run:
        print(json.dumps({
            "status": "dry_run_ok",
            "model_id": args.model_id,
            "qlora": {"bits": 4, "quant_type": "nf4", "r": args.lora_r, "alpha": args.lora_alpha},
            "hyperparams": {"epochs": args.epochs, "lr": args.lr, "effective_batch": args.batch_size * args.grad_accum},
        }, ensure_ascii=False, indent=2))
        return

    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    bnb_cfg = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16,
    )
    tokenizer = AutoTokenizer.from_pretrained(args.model_id, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        args.model_id, quantization_config=bnb_cfg, device_map="auto", trust_remote_code=True
    )
    peft_cfg = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )

    ds = load_dataset("json", data_files={"train": args.train_file, "validation": args.val_file})
    sft_cfg = SFTConfig(
        output_dir=args.output_dir,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_ratio=0.08,
        logging_steps=5,
        eval_strategy="epoch",
        save_strategy="epoch",
        max_length=args.max_seq_len,
        bf16=torch.cuda.is_bf16_supported(),
        fp16=not torch.cuda.is_bf16_supported(),
        report_to="none",
    )

    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=ds["train"],
        eval_dataset=ds["validation"],
        peft_config=peft_cfg,
        args=sft_cfg,
    )
    trainer.train()
    trainer.save_model(args.output_dir)

    hist_path = os.path.join(args.output_dir, "loss_history.json")
    with open(hist_path, "w", encoding="utf-8") as f:
        json.dump(trainer.state.log_history, f, ensure_ascii=False, indent=2)
    render_loss_svg(trainer.state.log_history, os.path.join(args.output_dir, "qlora_loss_curve.svg"))
    print(f"[DONE] QLoRA 权重与 Loss 曲线已导出至 {args.output_dir}")


if __name__ == "__main__":
    main()
