from pathlib import Path
import glob
import os
from PIL import Image

TARGET_WIDTH = 800
TARGET_HEIGHT = 480
ROW_BYTES = TARGET_WIDTH // 8  # 100 bajtů na řádek
BUF_SIZE = ROW_BYTES * TARGET_HEIGHT  # 48 000 bajtů

RED_MIN_R = 140
RED_MIN_DIFF = 100
BW_LUMA_THRESHOLD = 100


def _mask_to_image(buf: bytearray, invert: bool = False) -> Image.Image:
    """Převede 1bitový buffer (800x480, MSB-first) na kontrolní PNG."""
    img = Image.new("L", (TARGET_WIDTH, TARGET_HEIGHT), 0)
    px = img.load()
    for y in range(TARGET_HEIGHT):
        row_off = y * ROW_BYTES
        for x in range(TARGET_WIDTH):
            b = buf[row_off + (x // 8)]
            bit = (b >> (7 - (x % 8))) & 1
            if invert:
                bit ^= 1
            px[x, y] = 255 if bit else 0
    return img


def convert_png_to_bin(png_path: str, bin_path: str, save_debug: bool = True) -> None:
    img = Image.open(png_path).convert("RGB")

    # Pokud je obrázek na výšku, otočíme ho na landscape 800x480
    if img.width < img.height:
        print("Otáčím portrét na landscape 800x480...")
        img = img.rotate(270, expand=True)
    elif img.width != TARGET_WIDTH or img.height != TARGET_HEIGHT:
        print(f"Škáluji {img.width}x{img.height} na {TARGET_WIDTH}x{TARGET_HEIGHT}...")
        img = img.resize((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
    else:
        print(f"Obrázek již má správný formát {TARGET_WIDTH}x{TARGET_HEIGHT}.")

    bw_buffer = bytearray(BUF_SIZE)
    red_buffer = bytearray(BUF_SIZE)

    # Výchozí stav: BW bílá (0xFF), RED vypnutá (0x00)
    for i in range(BUF_SIZE):
        bw_buffer[i] = 0xFF
        red_buffer[i] = 0x00

    pixels = img.load()

    red_pixels = 0
    bw_and_red = 0
    red_only = 0

    for y in range(TARGET_HEIGHT):
        row_off = y * ROW_BYTES
        for x in range(TARGET_WIDTH):
            r, g, b = pixels[x, y]

            byte_idx = row_off + (x // 8)
            bit_pos = 7 - (x % 8)
            mask = 1 << bit_pos

            # Jas pro černou vs. bílou (Rec. 601)
            luminance = (r * 299 + g * 587 + b * 114) // 1000
            if luminance < BW_LUMA_THRESHOLD:
                bw_buffer[byte_idx] &= ~mask  # Černá
            else:
                bw_buffer[byte_idx] |= mask   # Bílá

       # Detekce sytě červené (včetně poloprůhledných sloupců, ale bez šedých hran textu)
            is_red = (
                (r >= 140)
                and (g < 75)
                and (b < 75)
                and ((r - max(g, b)) >= 95)
            )
            if is_red:
                red_buffer[byte_idx] |= mask
                red_pixels += 1
            else:
                red_buffer[byte_idx] &= ~mask

            bw_bit = (bw_buffer[byte_idx] >> bit_pos) & 1
            red_bit = (red_buffer[byte_idx] >> bit_pos) & 1
            if bw_bit and red_bit:
                bw_and_red += 1
            elif red_bit and not bw_bit:
                red_only += 1

    out_path = Path(bin_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(bw_buffer)
        f.write(red_buffer)

    file_size = out_path.stat().st_size
    print(f"Vytvořen binární soubor: {out_path} ({file_size} B)")
    print(
        f"Statistika RED: px={red_pixels}, BW1&RED1={bw_and_red}, RED1_only={red_only}"
    )

    if save_debug:
        bw_dbg = out_path.with_name(out_path.stem + "_debug_bw.png")
        red_dbg = out_path.with_name(out_path.stem + "_debug_red.png")
        _mask_to_image(bw_buffer, invert=False).save(bw_dbg)
        _mask_to_image(red_buffer, invert=False).save(red_dbg)
        print(f"Uloženy náhledy: {bw_dbg.name}, {red_dbg.name}")


if __name__ == "__main__":
    out_dir = "out"
    png_files = sorted(glob.glob(os.path.join(out_dir, "*.png")))
    png_files = [p for p in png_files if not os.path.basename(p).endswith(("_debug_bw.png", "_debug_red.png"))]

    if not png_files:
        print(f"Chyba: Ve složce '{out_dir}' nejsou žádné PNG obrázky.")
    else:
        for png_file in png_files:
            bin_file = os.path.splitext(png_file)[0] + ".bin"
            convert_png_to_bin(png_file, bin_file, save_debug=True)
