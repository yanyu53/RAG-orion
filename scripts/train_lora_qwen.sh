#!/usr/bin/env bash
set -euo pipefail

# 参考 Qwen 官方 finetune.py 参数风格
# 默认 LoRA 参数与 Qwen/finetune.py 一致：
# r=64 alpha=16 dropout=0.05 target_modules=c_attn,c_proj,w1,w2

MODEL_PATH="${MODEL_PATH:-Qwen/Qwen-7B-Chat}"
TRAIN_DATA="${TRAIN_DATA:-./data/train/clean_sft.json}"
OUTPUT_DIR="${OUTPUT_DIR:-./outputs/qwen_lora_vertical}"
EVAL_DATA="${EVAL_DATA:-}"
EPOCHS="${EPOCHS:-4}"
MAX_LEN="${MAX_LEN:-512}"
BATCH="${BATCH:-4}"
GRAD_ACC="${GRAD_ACC:-16}"
LR="${LR:-1e-5}"

LORA_R="${LORA_R:-64}"
LORA_ALPHA="${LORA_ALPHA:-16}"
LORA_DROPOUT="${LORA_DROPOUT:-0.05}"
LORA_TARGET="${LORA_TARGET:-c_attn,c_proj,w1,w2}"

python ../Qwen/finetune.py \
  --model_name_or_path "${MODEL_PATH}" \
  --data_path "${TRAIN_DATA}" \
  --output_dir "${OUTPUT_DIR}" \
  --num_train_epochs "${EPOCHS}" \
  --per_device_train_batch_size "${BATCH}" \
  --gradient_accumulation_steps "${GRAD_ACC}" \
  --learning_rate "${LR}" \
  --model_max_length "${MAX_LEN}" \
  --logging_steps 10 \
  --save_strategy "epoch" \
  --save_total_limit 3 \
  --gradient_checkpointing \
  --lazy_preprocess \
  --use_lora \
  --lora_r "${LORA_R}" \
  --lora_alpha "${LORA_ALPHA}" \
  --lora_dropout "${LORA_DROPOUT}" \
  --lora_target_modules "${LORA_TARGET}" \
  ${EVAL_DATA:+--eval_data_path "${EVAL_DATA}"}

echo "训练完成，LoRA 输出目录: ${OUTPUT_DIR}"
