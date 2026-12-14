#!/bin/bash
#SBATCH --job-name=openskyfi-gh200-smoke
#SBATCH --account=project_2023200
#SBATCH --partition=gputest
#SBATCH --time=00:10:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=72
#SBATCH --gres=gpu:gh200:1
#SBATCH --output=/scratch/project_2023200/openskyfi/logs/gpu-smoke-%j.out

set -euo pipefail
module load python-pytorch/2.13
cd /projappl/project_2023200/OpenSkyFI
nvidia-smi
srun python3 -c '
import torch, json
assert torch.cuda.is_available(), "CUDA/GH200 not available"
gpu=torch.cuda.get_device_name(0)
a=torch.randn(2048,2048,device="cuda")
b=a @ a
torch.cuda.synchronize()
print(json.dumps({"torch":torch.__version__, "gpu":gpu,
                  "shape":list(b.shape), "mean":float(b.mean()),
                  "status":"gpu-matrix-smoke-success"},indent=2))
'
echo "GPU verified. No training claimed; synthetic matrix only."
