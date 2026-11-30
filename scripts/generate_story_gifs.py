#!/usr/bin/env python3
"""Generate slow, calm, incremental animated GIFs for all 10 figures of
`self-healing-application` (9 illustrated editorial story diagrams + 1 native
Matplotlib growing-bar benchmark chart).

Design principles:
- Headline stays anchored throughout (never blinks).
- Regions reveal cumulatively with smoothstep ease-in-out alpha fades (0.72s)
  and slow reading holds (2.2s - 2.6s per step, 4.5s on the completed visual).
- Encoded via two-pass ffmpeg palettegen + paletteuse (diff_mode=rectangle)
  using true variable frame durations for razor-sharp quality and compact size.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "assets" / "images"
GIF_DIR = ROOT / "assets" / "gifs"
QA_DIR = Path(
    "/home/jupyter/.gemini/antigravity-cli/brain/8ec9e2ce-4bda-4491-95db-007752dd3872/scratch/gif_qa"
)

TARGET_W = 1040

# Each step is a list of normalized rectangles (x0, y0, x1, y1) in [0.0, 1.0],
# optionally paired with a list of excluded sub-rectangles ("exclude").
# Coordinates were verified directly on 5%-grid overlays of all 9 illustrations.
ILLUSTRATED_SPECS: List[Dict] = [
    {
        "src": "visual_01_cover_night_shift.png",
        "out": "visual_01_cover_night_shift.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.215)],
        "steps": [
            {"rects": [(0.00, 0.215, 0.502, 0.900)], "hold": 2.6},
            {"rects": [(0.502, 0.215, 1.00, 0.900)], "hold": 2.6},
            {"rects": [(0.00, 0.900, 1.00, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_02_two_halves_intelligence.png",
        "out": "visual_02_two_halves_intelligence.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.185)],
        "steps": [
            {"rects": [(0.00, 0.185, 0.508, 1.000)], "hold": 2.6},
            {"rects": [(0.508, 0.185, 1.00, 0.652)], "hold": 2.4},
            {"rects": [(0.508, 0.652, 1.00, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_03_blind_autofix_vs_clarify.png",
        "out": "visual_03_blind_autofix_vs_clarify.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.175)],
        "steps": [
            {
                "rects": [
                    (0.00, 0.175, 1.00, 0.255),
                    (0.00, 0.255, 0.305, 0.585),
                ],
                "hold": 2.1,
            },
            {"rects": [(0.305, 0.255, 0.635, 0.585)], "hold": 2.1},
            {"rects": [(0.635, 0.255, 1.00, 0.585)], "hold": 2.4},
            {
                "rects": [
                    (0.00, 0.585, 1.00, 0.675),
                    (0.00, 0.675, 0.315, 1.000),
                ],
                "hold": 2.1,
            },
            {"rects": [(0.315, 0.675, 0.650, 1.000)], "hold": 2.3},
            {"rects": [(0.650, 0.675, 1.00, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_04_landscape_three_pieces.png",
        "out": "visual_04_landscape_three_pieces.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.205)],
        "steps": [
            {"rects": [(0.00, 0.205, 0.348, 1.000)], "hold": 2.5},
            {"rects": [(0.348, 0.205, 0.655, 1.000)], "hold": 2.5},
            {"rects": [(0.655, 0.205, 1.000, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_06_night_shift_architecture.png",
        "out": "visual_06_night_shift_architecture.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.200)],
        "steps": [
            {"rects": [(0.00, 0.200, 0.251, 1.000)], "hold": 2.2},
            {"rects": [(0.251, 0.200, 0.492, 1.000)], "hold": 2.3},
            {"rects": [(0.492, 0.200, 0.733, 1.000)], "hold": 2.4},
            {"rects": [(0.733, 0.200, 1.000, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_07_three_outcomes_pipeline.png",
        "out": "visual_07_three_outcomes_pipeline.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.195)],
        "steps": [
            {
                "rects": [(0.00, 0.195, 0.215, 1.000)],
                "exclude": [
                    (0.185, 0.530, 0.220, 0.625),
                    (0.165, 0.620, 0.220, 0.880),
                ],
                "hold": 2.0,
            },
            {
                "rects": [
                    (0.185, 0.300, 0.285, 0.556),
                    (0.215, 0.195, 1.000, 0.462),
                ],
                "hold": 2.4,
            },
            {
                "rects": [
                    (0.175, 0.556, 0.285, 0.622),
                    (0.265, 0.462, 1.000, 0.712),
                ],
                "exclude": [(0.262, 0.660, 0.348, 0.720)],
                "hold": 2.5,
            },
            {
                "rects": [
                    (0.160, 0.618, 0.285, 0.890),
                    (0.260, 0.658, 0.352, 0.722),
                    (0.265, 0.712, 1.000, 1.000),
                ],
                "hold": 4.8,
            },
        ],
    },
    {
        "src": "visual_08_zero_pager_fatigue.png",
        "out": "visual_08_zero_pager_fatigue.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.210)],
        "steps": [
            {"rects": [(0.00, 0.265, 0.342, 0.935)], "hold": 2.4},
            {
                "rects": [
                    (0.295, 0.210, 0.382, 0.270),
                    (0.295, 0.930, 0.382, 1.000),
                    (0.342, 0.265, 0.658, 0.935),
                ],
                "hold": 2.5,
            },
            {
                "rects": [
                    (0.615, 0.210, 0.702, 0.270),
                    (0.615, 0.930, 0.702, 1.000),
                    (0.658, 0.265, 1.000, 1.000),
                ],
                "hold": 4.6,
            },
        ],
    },
    {
        "src": "visual_09_six_memory_layers_flywheel.png",
        "out": "visual_09_six_memory_layers_flywheel.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.195)],
        "steps": [
            {"rects": [(0.00, 0.195, 0.445, 0.688)], "hold": 2.3},
            {"rects": [(0.00, 0.688, 0.445, 1.000)], "hold": 2.3},
            {"rects": [(0.445, 0.195, 1.000, 0.688)], "hold": 2.5},
            {"rects": [(0.445, 0.688, 1.000, 1.000)], "hold": 4.6},
        ],
    },
    {
        "src": "visual_10_final_takeaway_rules.png",
        "out": "visual_10_final_takeaway_rules.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.276)],
        "steps": [
            {"rects": [(0.00, 0.276, 0.495, 0.478)], "hold": 2.0},
            {"rects": [(0.00, 0.478, 0.495, 0.698)], "hold": 2.0},
            {"rects": [(0.00, 0.698, 0.495, 1.000)], "hold": 2.2},
            {"rects": [(0.495, 0.276, 1.000, 0.506)], "hold": 2.1},
            {"rects": [(0.495, 0.506, 1.000, 0.716)], "hold": 2.1},
            {"rects": [(0.495, 0.716, 1.000, 1.000)], "hold": 4.8},
        ],
    },
    {
        "src": "visual_11_night_shift_trace.png",
        "out": "visual_11_night_shift_trace.gif",
        "anchor": [(0.00, 0.00, 1.00, 0.205)],
        "steps": [
            {"rects": [(0.000, 0.205, 0.321, 0.606)], "hold": 2.2},
            {"rects": [(0.321, 0.205, 0.656, 0.606)], "hold": 2.4},
            {"rects": [(0.656, 0.205, 1.000, 0.606)], "hold": 2.4},
            {"rects": [(0.000, 0.606, 0.321, 1.000)], "hold": 2.2},
            {"rects": [(0.321, 0.606, 0.656, 1.000)], "hold": 2.4},
            {"rects": [(0.656, 0.606, 1.000, 1.000)], "hold": 4.8},
        ],
    },
]


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def sample_paper_color(arr: np.ndarray) -> Tuple[int, int, int]:
    """Sample median color of the 12px outer paper border so masked areas match invisibly."""
    border = np.concatenate(
        [
            arr[:12, :, :].reshape(-1, 3),
            arr[-12:, :, :].reshape(-1, 3),
            arr[:, :12, :].reshape(-1, 3),
            arr[:, -12:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    med = np.median(border, axis=0).astype(int)
    return int(med[0]), int(med[1]), int(med[2])


def build_mask(
    w: int,
    h: int,
    rects: Sequence[Tuple[float, float, float, float]],
    exclude: Sequence[Tuple[float, float, float, float]] = (),
    feather: float = 3.0,
) -> np.ndarray:
    """Create a soft-feathered [0..1] float mask for a union of rectangles."""
    mask_img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask_img)
    for x0, y0, x1, y1 in rects:
        draw.rectangle(
            [int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h))],
            fill=255,
        )
    for x0, y0, x1, y1 in exclude:
        draw.rectangle(
            [int(round(x0 * w)), int(round(y0 * h)), int(round(x1 * w)), int(round(y1 * h))],
            fill=0,
        )
    if feather > 0:
        mask_img = mask_img.filter(ImageFilter.GaussianBlur(radius=feather))
    return np.asarray(mask_img, dtype=np.float32) / 255.0


def add_progress_bar(frame: np.ndarray, progress: float) -> np.ndarray:
    """Paint a whisper-subtle 3px progress hairline along the bottom edge."""
    h, w, _ = frame.shape
    out = frame.copy()
    bar_h = 3
    y0 = h - bar_h
    # Subtle slate track (#E2E8F0) + emerald teal fill (#0D9488)
    out[y0:h, :, :] = (226, 232, 240)
    fill_w = max(0, min(w, int(round(w * max(0.0, min(1.0, progress))))))
    if fill_w > 0:
        out[y0:h, :fill_w, :] = (13, 148, 136)
    return out


def encode_frames_ffmpeg(
    frames_with_durations: List[Tuple[np.ndarray, float]],
    out_gif: Path,
    palette_reference_frame: np.ndarray,
) -> int:
    """Encode variable-duration frames into a crisp, optimized GIF using ffmpeg."""
    out_gif.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gif_enc_") as tmp:
        tmp_path = Path(tmp)
        ref_path = tmp_path / "ref_full.png"
        Image.fromarray(palette_reference_frame).save(ref_path)

        palette_path = tmp_path / "palette.png"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(ref_path),
                "-vf",
                "palettegen=max_colors=256:stats_mode=full",
                str(palette_path),
            ],
            check=True,
        )

        concat_lines = []
        for idx, (arr, dur) in enumerate(frames_with_durations):
            fp = tmp_path / f"f_{idx:04d}.png"
            Image.fromarray(arr).save(fp)
            concat_lines.append(f"file '{fp.as_posix()}'")
            concat_lines.append(f"duration {dur:.3f}")
        # ffmpeg concat demuxer requires repeating the final file line
        last_fp = tmp_path / f"f_{len(frames_with_durations) - 1:04d}.png"
        concat_lines.append(f"file '{last_fp.as_posix()}'")

        concat_file = tmp_path / "frames.txt"
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-i",
                str(palette_path),
                "-lavfi",
                "paletteuse=dither=none:diff_mode=rectangle",
                "-loop",
                "0",
                str(out_gif),
            ],
            check=True,
        )
    return out_gif.stat().st_size


def save_keyframe_strip(keyframes: List[np.ndarray], qa_path: Path) -> None:
    """Save a compact 2-column QA contact sheet of every held keyframe."""
    qa_path.parent.mkdir(parents=True, exist_ok=True)
    cols = 2 if len(keyframes) <= 4 else 3
    rows = (len(keyframes) + cols - 1) // cols
    tw = 480
    th = int(round(tw * keyframes[0].shape[0] / keyframes[0].shape[1]))
    pad = 12
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * th + (rows + 1) * pad), (241, 245, 249))
    draw = ImageDraw.Draw(sheet)
    for idx, kf in enumerate(keyframes):
        r, c = divmod(idx, cols)
        im = Image.fromarray(kf).resize((tw, th), Image.LANCZOS)
        x = pad + c * (tw + pad)
        y = pad + r * (th + pad)
        sheet.paste(im, (x, y))
        draw.rectangle([x + 6, y + 6, x + 78, y + 26], fill=(15, 23, 42))
        draw.text((x + 12, y + 10), f"Step {idx + 1}", fill=(255, 255, 255))
    sheet.save(qa_path, quality=86)


def render_illustrated_gif(spec: Dict) -> str:
    src_path = IMG_DIR / spec["src"]
    out_path = GIF_DIR / spec["out"]

    orig = Image.open(src_path).convert("RGB")
    target_h = int(round(TARGET_W * orig.height / orig.width))
    # Ensure even height for cleanest encoding
    if target_h % 2 == 1:
        target_h += 1
    resized = orig.resize((TARGET_W, target_h), Image.LANCZOS)
    full_arr = np.asarray(resized, dtype=np.float32)

    paper_rgb = sample_paper_color(full_arr.astype(np.uint8))
    paper_arr = np.empty_like(full_arr)
    paper_arr[:, :, 0] = paper_rgb[0]
    paper_arr[:, :, 1] = paper_rgb[1]
    paper_arr[:, :, 2] = paper_rgb[2]

    anchor_mask = build_mask(TARGET_W, target_h, spec["anchor"], feather=2.0)
    cum_mask = anchor_mask.copy()

    frames: List[Tuple[np.ndarray, float]] = []
    keyframes: List[np.ndarray] = []

    def compose(mask_2d: np.ndarray, progress: float) -> np.ndarray:
        m = mask_2d[:, :, None]
        blended = np.clip(paper_arr * (1.0 - m) + full_arr * m, 0, 255).astype(np.uint8)
        return add_progress_bar(blended, progress)

    # Brief calm opening showing title anchored on warm cream (0.65s)
    frames.append((compose(anchor_mask, 0.0), 0.65))

    n_steps = len(spec["steps"])
    fade_frames = 5
    fade_tick = 0.14  # 5 * 0.14s = 0.70s smooth, unhurried fade-in with crisp compact frames

    for idx, step in enumerate(spec["steps"]):
        step_mask = build_mask(
            TARGET_W,
            target_h,
            step["rects"],
            step.get("exclude", ()),
            feather=3.0,
        )
        prev_prog = idx / n_steps
        next_prog = (idx + 1) / n_steps

        # Smooth ease-in-out fade of the new step on top of cumulative mask
        for f in range(1, fade_frames + 1):
            alpha = smoothstep(f / fade_frames)
            cur_mask = np.maximum(cum_mask, step_mask * alpha)
            cur_prog = prev_prog + (next_prog - prev_prog) * alpha
            frames.append((compose(cur_mask, cur_prog), fade_tick))

        cum_mask = np.maximum(cum_mask, step_mask)
        # For the final step, snap to 100% full original image so zero pixel is ever softened
        if idx == n_steps - 1:
            held_frame = add_progress_bar(full_arr.astype(np.uint8), 1.0)
        else:
            held_frame = compose(cum_mask, next_prog)

        frames.append((held_frame, step["hold"]))
        keyframes.append(held_frame)

    # Gentle 0.65s fade reset of body content back to title-only canvas (zero jarring jump!)
    reset_frames = 6
    for f in range(1, reset_frames + 1):
        alpha = 1.0 - smoothstep(f / reset_frames)
        cur_mask = np.maximum(anchor_mask, cum_mask * alpha)
        frames.append((compose(cur_mask, alpha), 0.10))

    size_bytes = encode_frames_ffmpeg(
        frames,
        out_path,
        add_progress_bar(full_arr.astype(np.uint8), 1.0),
    )
    save_keyframe_strip(keyframes, QA_DIR / f"{out_path.stem}_keyframes.jpg")
    total_dur = sum(d for _, d in frames)
    return f"OK {out_path.name}: {len(frames)} frames, {total_dur:.1f}s loop, {size_bytes // 1024} KB"


def render_chart_gif() -> str:
    """Render Figure 5 (2-panel Matplotlib benchmark chart) with smooth incremental
    bar growth one bar at a time — 100% crisp vector rendering."""
    out_path = GIF_DIR / "chart_01_ambiguity_and_batch_dedup.gif"

    PALETTE = {
        "paper": "#FAF9F6",
        "surface": "#FFFFFF",
        "ink": "#0F172A",
        "sub": "#334155",
        "spine": "#CBD5E1",
        "slate": "#94A3B8",
        "cobalt": "#1D4ED8",
        "teal": "#0D9488",
        "amber": "#D97706",
        "coral": "#E11D48",
    }

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "Helvetica"]
    plt.rcParams["axes.edgecolor"] = PALETTE["spine"]
    plt.rcParams["axes.linewidth"] = 0.9

    labels_a = ["Clean Human\nTicket", "Raw Error Log\n(Blind Guess)", "Raw Error Log +\n1-Click Clarify"]
    vals_a = [68.0, 31.5, 54.8]
    cols_a = [PALETTE["slate"], PALETTE["coral"], PALETTE["teal"]]
    tags_a = ["68.0%", "31.5% (Drops!)", "54.8% (+74% Lift)"]

    labels_b = ["1 Agent Per\nRaw Log Line", "30-Min Window\nGrouping", "+ Case Diary\nMemory Check"]
    vals_b = [100.0, 8.0, 1.5]
    cols_b = [PALETTE["coral"], PALETTE["amber"], PALETTE["cobalt"]]
    tags_b = ["100% (Runaway)", "8.0%", "1.5% (-98.5% Cost)"]

    # Target ~1040 x 408
    fig_w, fig_h, dpi = 10.4, 4.08, 100

    def draw_chart_frame(heights_a, alphas_a, heights_b, alphas_b, progress: float) -> np.ndarray:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(fig_w, fig_h), dpi=dpi)
        fig.patch.set_facecolor(PALETTE["paper"])

        for ax, labels, heights, alphas, cols, tags, title, ylabel, ytop in [
            (ax1, labels_a, heights_a, alphas_a, cols_a, tags_a,
             "A. Why Silent Guessing Fails on Raw Logs", "Verified Fix Accuracy (%)", 82),
            (ax2, labels_b, heights_b, alphas_b, cols_b, tags_b,
             "B. Cutting 98.5% of Sandbox Waste via Batching", "Relative Container Runs (%)", 118),
        ]:
            ax.set_facecolor(PALETTE["surface"])
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="y", linestyle="--", alpha=0.45, color=PALETTE["spine"], zorder=0)
            x = np.arange(len(labels))
            bars = ax.bar(x, heights, width=0.48, color=cols, zorder=3)
            ax.set_ylim(0, ytop)
            ax.set_xticks(x)
            ax.set_xticklabels(labels, fontsize=8.8, fontweight="bold", color=PALETTE["ink"])
            ax.set_ylabel(ylabel, fontsize=9.2, fontweight="bold", color=PALETTE["sub"])
            ax.set_title(title, fontsize=11.0, fontweight="bold", color=PALETTE["ink"], pad=10)
            ax.tick_params(axis="y", labelsize=8.5, colors=PALETTE["sub"])

            offset = ytop * 0.025
            for rect, h_val, a_lbl, txt in zip(bars, heights, alphas, tags):
                if a_lbl > 0.02:
                    ax.text(
                        rect.get_x() + rect.get_width() / 2,
                        h_val + offset,
                        txt,
                        ha="center",
                        va="bottom",
                        fontsize=9.2,
                        fontweight="bold",
                        color=PALETTE["ink"],
                        alpha=a_lbl,
                    )

        plt.tight_layout(pad=1.6)
        fig.canvas.draw()
        buf = np.asarray(fig.canvas.buffer_rgba(), dtype=np.uint8)[:, :, :3].copy()
        plt.close(fig)
        return add_progress_bar(buf, progress)

    frames: List[Tuple[np.ndarray, float]] = []
    keyframes: List[np.ndarray] = []

    ha = [0.0, 0.0, 0.0]
    aa = [0.0, 0.0, 0.0]
    hb = [0.0, 0.0, 0.0]
    ab = [0.0, 0.0, 0.0]

    # Opening clean empty axes (0.7s)
    frames.append((draw_chart_frame(ha, aa, hb, ab, 0.0), 0.70))

    grow_steps = 8
    grow_tick = 0.085  # ~0.68s smooth upward bar growth
    bar_sequence = [
        ("a", 0, 2.0),
        ("a", 1, 2.2),
        ("a", 2, 2.6),
        ("b", 0, 2.0),
        ("b", 1, 2.0),
        ("b", 2, 4.8),
    ]

    for step_idx, (panel, b_idx, hold) in enumerate(bar_sequence):
        prev_p = step_idx / len(bar_sequence)
        next_p = (step_idx + 1) / len(bar_sequence)
        for f in range(1, grow_steps + 1):
            e = smoothstep(f / grow_steps)
            if panel == "a":
                ha[b_idx] = vals_a[b_idx] * e
                aa[b_idx] = smoothstep((f - 2) / (grow_steps - 2)) if f > 2 else 0.0
            else:
                hb[b_idx] = vals_b[b_idx] * e
                ab[b_idx] = smoothstep((f - 2) / (grow_steps - 2)) if f > 2 else 0.0
            frames.append((draw_chart_frame(ha, aa, hb, ab, prev_p + (next_p - prev_p) * e), grow_tick))

        if panel == "a":
            ha[b_idx], aa[b_idx] = vals_a[b_idx], 1.0
        else:
            hb[b_idx], ab[b_idx] = vals_b[b_idx], 1.0
        kf = draw_chart_frame(ha, aa, hb, ab, next_p)
        frames.append((kf, hold))
        keyframes.append(kf)

    # Gentle reset shrink-down (0.55s)
    for f in range(1, 6):
        e = 1.0 - smoothstep(f / 5)
        frames.append((
            draw_chart_frame([v * e for v in vals_a], [e]*3, [v * e for v in vals_b], [e]*3, e),
            0.10,
        ))

    final_ref = keyframes[-1]
    size_bytes = encode_frames_ffmpeg(frames, out_path, final_ref)
    save_keyframe_strip(keyframes, QA_DIR / f"{out_path.stem}_keyframes.jpg")
    total_dur = sum(d for _, d in frames)
    return f"OK {out_path.name}: {len(frames)} frames, {total_dur:.1f}s loop, {size_bytes // 1024} KB"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate slow incremental GIFs for self-healing-application.")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker processes.")
    args = parser.parse_args()

    GIF_DIR.mkdir(parents=True, exist_ok=True)
    QA_DIR.mkdir(parents=True, exist_ok=True)

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(render_illustrated_gif, spec) for spec in ILLUSTRATED_SPECS]
        futs.append(pool.submit(render_chart_gif))
        for fut in as_completed(futs):
            print(" ", fut.result(), flush=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
