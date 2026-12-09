#!/bin/bash
#SBATCH --job-name=va-gpu
#SBATCH --account=project_XXXXXXX
#SBATCH --partition=gpumedium
#SBATCH --time=12:00:00
#SBATCH --nodes=1
#SBATCH --gres=gpu:gh200:1
#SBATCH --cpus-per-task=72
#SBATCH --export=HOME,CSC_ENV_INIT_NON_INTERACTIVE=yes
#SBATCH --output=logs/gpu_%j.out
# TEMPLATE for roadmap milestone M3 (deep-learning roof-equipment / free-area segmentation on MML
# orthophotos + DSM). Roihu GPU nodes are ARM (Grace-Hopper GH200): submit from roihu-gpu.csc.fi and
# build a separate aarch64 environment (CUDA-enabled PyTorch container) - the CPU env will not run here.
# Start with `--partition=gputest --time=0:15:00` to check the environment.
set -euo pipefail
nvidia-smi
srun python -c "import torch; print(torch.__version__, torch.cuda.is_available())"
# srun python train_roof_segmentation.py --tiles $SCR/ortho --labels $SCR/labels --out $SCR/models  # M3
