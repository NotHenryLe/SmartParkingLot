"""Proves the GPU trains: python -m spl_ml.gpu_check. Exits 1 when CUDA is unavailable."""

import sys

STEPS = 20


def main() -> int:
    import torch
    from torch import nn

    print(f"torch {torch.__version__} (CUDA build {torch.version.cuda})")
    available = torch.cuda.is_available()
    print(f"cuda available: {available}")
    if not available:
        print("CUDA is unavailable: plan 4b cannot train without it.")
        return 1
    print(f"device: {torch.cuda.get_device_name(0)}")
    print(f"capability: {torch.cuda.get_device_capability(0)}")

    device = torch.device("cuda:0")
    model = nn.Sequential(
        nn.Conv2d(3, 16, 3, padding=1), nn.ReLU(), nn.Conv2d(16, 4, 3, padding=1)
    ).to(device)
    optimiser = torch.optim.SGD(model.parameters(), lr=0.01)
    loss = torch.tensor(0.0)
    for _ in range(STEPS):
        batch = torch.randn(8, 3, 64, 64, device=device)
        loss = model(batch).pow(2).mean()
        optimiser.zero_grad()
        loss.backward()
        optimiser.step()
    torch.cuda.synchronize()
    print(f"{STEPS} optimiser steps finished, last loss {loss.item():.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
