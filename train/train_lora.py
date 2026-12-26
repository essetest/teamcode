"""LoRA 학습. SFT(정답 학습) 후 선택적으로 DPO(사람 수정본 선호 학습).

SFT: python train/train_lora.py sft --model <safetensors 폴더> --data ds/sft.jsonl --out out/site-v1
DPO: python train/train_lora.py dpo --model <safetensors 폴더> --data ds/dpo.jsonl --out out/site-v1-dpo --adapter out/site-v1
"""
import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")     # 외부 접속 시도 차단

import torch
from datasets import Dataset
from peft import LoraConfig, PeftModel, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from trl import DPOConfig, DPOTrainer, SFTConfig, SFTTrainer
from trl.chat_template_utils import get_training_chat_template


def read(path):
    return [json.loads(s) for s in Path(path).read_text(encoding="utf-8").splitlines()]


def encode(tok, rows, max_len, thinking):
    """모델이 작성한 부분만 학습 대상으로 표시(labels). 도구 결과·지시문은 -100 으로 제외."""
    template, out, skipped = get_training_chat_template(tok, require_prefix_preservation=False), [], 0
    for r in rows:
        e = tok.apply_chat_template(r["messages"], tools=r["tools"] or None, chat_template=template, tokenize=True,
                                    return_dict=True, return_assistant_tokens_mask=True, enable_thinking=thinking)
        ids, mask = e["input_ids"], e["assistant_masks"]
        if not any(mask):
            raise SystemExit("대화 양식이 학습 구간 표시를 지원하지 않음. TRL 지원 모델 확인 필요")
        if len(ids) > max_len:                  # 중간 절단 시 도구 호출이 깨지므로 제외
            skipped += 1
            continue
        out.append({"input_ids": ids, "labels": [t if m else -100 for t, m in zip(ids, mask)]})
    print(f"학습 {len(out)}건, 길이 초과 제외 {skipped}건 (한도 {max_len}토큰)")
    if not out:
        raise SystemExit("학습 데이터 없음")
    return Dataset.from_list(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["sft", "dpo"])
    p.add_argument("--model", required=True)
    p.add_argument("--data", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--adapter", help="DPO 시작점으로 사용할 SFT LoRA")
    p.add_argument("--rank", type=int, default=16)
    p.add_argument("--lr", type=float)
    p.add_argument("--epochs", type=float, default=2)
    p.add_argument("--max-len", type=int, default=16384)
    p.add_argument("--qlora", action="store_true", help="4비트 적재. GPU 메모리 부족 시 사용")
    p.add_argument("--thinking", action="store_true", help="teamcode.yaml 의 model.thinking 과 같은 값 사용")
    p.add_argument("--max-steps", type=int, default=-1)
    a = p.parse_args()

    tok = AutoTokenizer.from_pretrained(a.model)
    gpu = torch.cuda.is_available()
    dtype = torch.bfloat16 if gpu else torch.float32
    quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype) if a.qlora else None
    model = AutoModelForCausalLM.from_pretrained(a.model, dtype=dtype, quantization_config=quant, device_map="auto" if gpu else None)
    if a.qlora:
        model = prepare_model_for_kbit_training(model)
    # 언어 모델 선형 계층 전체. 비전 계층 제외(텍스트 전용)
    lora = LoraConfig(r=a.rank, lora_alpha=a.rank, lora_dropout=0.0, bias="none", task_type="CAUSAL_LM",
                      target_modules="all-linear", exclude_modules=r".*(visual|vision).*")
    common = dict(output_dir=a.out + "/ckpt", num_train_epochs=a.epochs, max_steps=a.max_steps, per_device_train_batch_size=1,
                  gradient_accumulation_steps=4, gradient_checkpointing=gpu, bf16=gpu, use_cpu=not gpu, logging_steps=1 if a.max_steps > 0 else 10,
                  save_strategy="no", report_to="none", seed=0, warmup_steps=5, lr_scheduler_type="cosine")
    if a.mode == "sft":
        t = SFTTrainer(model=model, args=SFTConfig(learning_rate=a.lr or 1e-4, max_length=a.max_len, **common),
                       train_dataset=encode(tok, read(a.data), a.max_len, a.thinking), processing_class=tok, peft_config=lora)
    else:
        rows = [{k: r[k] for k in ("prompt", "chosen", "rejected")} for r in read(a.data)]
        if not rows:
            raise SystemExit("DPO 데이터 없음")
        if a.adapter:
            model, lora = PeftModel.from_pretrained(model, a.adapter, is_trainable=True), None
        t = DPOTrainer(model=model, args=DPOConfig(learning_rate=a.lr or 1e-5, max_length=a.max_len, **common),
                       train_dataset=Dataset.from_list(rows), processing_class=tok, peft_config=lora)
    t.train()
    t.save_model(a.out)
    Path(a.out, "train_args.json").write_text(json.dumps(vars(a), ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", a.out)


if __name__ == "__main__":
    main()
