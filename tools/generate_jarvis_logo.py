"""Generate clean, minimalist light-mode J.A.R.V.I.S brand mark and Windows ICO."""
from pathlib import Path
from PIL import Image, ImageDraw


def build_jarvis_light_logo(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 1024  # 4x supersampling for silky antialiased curves
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Pure porcelain-white squircle base with subtle hairline rim
    pad = 48
    radius = 220
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=radius,
        fill=(255, 255, 255, 255),
        outline=(221, 229, 240, 255),
        width=10,
    )

    # Whisper soft-blue radial halo ring inside card
    cx, cy = size // 2, size // 2
    halo_r = 324
    draw.ellipse(
        (cx - halo_r, cy - halo_r, cx + halo_r, cy + halo_r),
        fill=(246, 250, 255, 255),
        outline=(216, 228, 246, 255),
        width=8,
    )

    # Calm sapphire-slate segmented orbital precision arcs
    outer_r = 286
    bbox_outer = (cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r)
    accent = (59, 108, 196, 255)      # Refined executive sapphire-slate
    accent_soft = (148, 179, 224, 255)
    slate = (30, 41, 59, 255)

    draw.arc(bbox_outer, start=215, end=338, fill=accent, width=22)
    draw.arc(bbox_outer, start=35, end=162, fill=accent, width=22)

    mid_r = 228
    bbox_mid = (cx - mid_r, cy - mid_r, cx + mid_r, cy + mid_r)
    draw.arc(bbox_mid, start=300, end=70, fill=accent_soft, width=12)
    draw.arc(bbox_mid, start=120, end=250, fill=accent_soft, width=12)

    # Geometric minimalist 'J' monogram + precision core dot
    draw.rounded_rectangle((cx - 72, cy - 118, cx + 82, cy - 82), radius=18, fill=slate)
    draw.rectangle((cx + 22, cy - 100, cx + 62, cy + 48), fill=slate)
    hook_box = (cx - 88, cy - 28, cx + 62, cy + 122)
    draw.arc(hook_box, start=0, end=180, fill=slate, width=40)
    # Round tip of the J hook
    draw.ellipse((cx - 88, cy + 28, cx - 48, cy + 68), fill=slate)
    # Precision orbital accent node
    node_r = 22
    nx, ny = cx - 68, cy - 26
    draw.ellipse((nx - node_r, ny - node_r, nx + node_r, ny + node_r), fill=accent)

    png_256 = img.resize((256, 256), Image.Resampling.LANCZOS)
    png_path = out_dir / "jarvis_mark.png"
    png_256.save(png_path, format="PNG")

    ico_path = out_dir / "jarvis.ico"
    png_256.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"GENERATED: {png_path} & {ico_path}")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    build_jarvis_light_logo(root / "assets" / "icons")
