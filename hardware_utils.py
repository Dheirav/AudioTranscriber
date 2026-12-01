"""Hardware detection and automatic model recommendation."""

import subprocess
import os


def get_gpu_info():
    """Get NVIDIA GPU info (name, VRAM in GB).

    "available" also requires CTranslate2 to see the device. nvidia-smi alone
    only proves the driver is there, and recommending CUDA on a machine whose
    CUDA runtime does not load just moves the crash to model load.
    """
    from transcriber import cuda_available

    if not cuda_available():
        return {"name": None, "vram_gb": 0, "available": False}
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            line = result.stdout.strip().split("\n")[0]
            name, vram_mb = line.split(", ")
            vram_gb = int(vram_mb) / 1024
            return {"name": name.strip(), "vram_gb": round(vram_gb, 1), "available": True}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {"name": None, "vram_gb": 0, "available": False}


def get_cpu_info():
    """Get CPU info (name, core count)."""
    cpu_name = "Unknown CPU"
    cores = os.cpu_count() or 4
    
    try:
        with open("/proc/cpuinfo", "r") as f:
            for line in f:
                if line.startswith("model name"):
                    cpu_name = line.split(":")[1].strip()
                    break
    except FileNotFoundError:
        pass
    
    return {"name": cpu_name, "cores": cores}


def get_ram_gb():
    """Get total RAM in GB."""
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    kb = int(line.split()[1])
                    return round(kb / (1024 * 1024), 1)
    except FileNotFoundError:
        pass
    return 8  # Default assumption


# Smallest card each model is recommended on. Peak VRAM measured at float16
# in benchmarks/RESULTS.md: large-v3 about 5.1 GB, medium 2.2 to 2.6, small 0.8
# to 1.1, base about 0.5. The thresholds add roughly 2 GB of headroom for the
# desktop and other apps (Windows was already using 1.9 GB on the benchmark
# card), which is a judgement and not a measurement. The old figures (10, 6, 3)
# were the original OpenAI Whisper's and sent an 8 GB card to medium.
LARGE_V3_MIN_GB = 7
MEDIUM_MIN_GB = 4.5
SMALL_MIN_GB = 2.5
BASE_MIN_GB = 1.5


def recommend_settings():
    """
    Analyze hardware and recommend optimal transcription settings.
    
    Returns:
        dict with: model, device, compute_type, fast_mode, reason
    """
    gpu = get_gpu_info()
    cpu = get_cpu_info()
    ram = get_ram_gb()
    
    # Default to CPU
    device = "cpu"
    compute_type = "int8"
    model = "tiny"
    fast_mode = True
    reasons = []
    
    if gpu["available"]:
        vram = gpu["vram_gb"]
        device = "cuda"
        compute_type = "float16"
        
        if vram >= LARGE_V3_MIN_GB:
            model = "large-v3"
            fast_mode = False
            reasons.append(f"GPU has {vram}GB VRAM - can run largest model")
        elif vram >= MEDIUM_MIN_GB:
            model = "medium"
            fast_mode = False
            reasons.append(f"GPU has {vram}GB VRAM - medium model recommended")
        elif vram >= SMALL_MIN_GB:
            model = "small"
            fast_mode = False
            reasons.append(f"GPU has {vram}GB VRAM - small model recommended")
        elif vram >= BASE_MIN_GB:
            model = "base"
            fast_mode = False
            reasons.append(f"GPU has {vram}GB VRAM - base model recommended")
        else:
            model = "tiny"
            fast_mode = True
            reasons.append(f"GPU has limited VRAM ({vram}GB) - using tiny model")
    else:
        reasons.append("No usable CUDA GPU detected - using CPU")
        
        # CPU-based recommendations
        if ram >= 16 and cpu["cores"] >= 8:
            model = "small"
            fast_mode = False
            reasons.append(f"Good CPU ({cpu['cores']} cores, {ram}GB RAM)")
        elif ram >= 8 and cpu["cores"] >= 4:
            model = "base"
            fast_mode = True
            reasons.append(f"Moderate CPU ({cpu['cores']} cores, {ram}GB RAM)")
        else:
            model = "tiny"
            fast_mode = True
            reasons.append(f"Limited resources - using fastest settings")
    
    return {
        "model": model,
        "device": device,
        "compute_type": compute_type,
        "fast_mode": fast_mode,
        "reasons": reasons,
        "hardware": {
            "gpu": gpu,
            "cpu": cpu,
            "ram_gb": ram
        }
    }


def print_hardware_summary():
    """Print a formatted hardware summary."""
    gpu = get_gpu_info()
    cpu = get_cpu_info()
    ram = get_ram_gb()
    
    print("\n╔═══════════════════════════════════════════════════╗")
    print("║              HARDWARE DETECTION                   ║")
    print("╠═══════════════════════════════════════════════════╣")
    
    if gpu["available"]:
        print(f"║  GPU:  {gpu['name'][:40]:<40} ║")
        print(f"║        VRAM: {gpu['vram_gb']}GB{' ' * 34}║")
    else:
        print("║  GPU:  Not detected (CUDA unavailable)           ║")
    
    print(f"║  CPU:  {cpu['name'][:40]:<40} ║")
    print(f"║        Cores: {cpu['cores']:<33} ║")
    print(f"║  RAM:  {ram}GB{' ' * 38}║")
    print("╚═══════════════════════════════════════════════════╝")


def print_recommendation(rec):
    """Print the recommended settings."""
    print("\n┌───────────────────────────────────────────────────┐")
    print("│            RECOMMENDED SETTINGS                   │")
    print("├───────────────────────────────────────────────────┤")
    print(f"│  Model:  {rec['model']:<39} │")
    print(f"│  Device: {rec['device'].upper():<39} │")
    print(f"│  Mode:   {'Fast (greedy)' if rec['fast_mode'] else 'Quality (beam search)':<39} │")
    print("├───────────────────────────────────────────────────┤")
    for reason in rec["reasons"]:
        # Truncate long reasons
        r = reason[:45] + "..." if len(reason) > 45 else reason
        print(f"│  • {r:<45} │")
    print("└───────────────────────────────────────────────────┘")


if __name__ == "__main__":
    # Test the module
    print_hardware_summary()
    rec = recommend_settings()
    print_recommendation(rec)
