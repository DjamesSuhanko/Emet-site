#!/usr/bin/env python3
"""Adiciona um fundo WebP com --title, --description e --id obrigatórios."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unicodedata

try:
    from PIL import Image
except ImportError:
    sys.exit("Instale o Pillow: python3 -m pip install Pillow")

ROOT = Path(__file__).resolve().parent


def atomic_write(path, data):
    """Publica o arquivo completo, sem deixar conteúdo parcial no destino."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".background-", delete=False) as output:
            temporary = Path(output.name)
            output.write(data)
        temporary.chmod(0o644)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_webp(path):
    data = path.read_bytes()
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "WEBP":
            raise ValueError(f"O arquivo deve estar em formato WebP: {path}")
        if image.is_animated:
            raise ValueError(f"Use uma imagem estática: {path}")
        width, height = image.size
        if max(width, height) > 16384 or width * height > 40_000_000:
            raise ValueError(f"Dimensões acima do limite aceito pelo app: {path}")
        image.load()
        return data, image.copy()


def add_background(source, directory, title, description, image_id):
    title, description = title.strip(), description.strip()
    if not title or not description:
        raise ValueError("title e description não podem ser vazios.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", image_id):
        raise ValueError("id deve ter de 1 a 64 caracteres: letras minúsculas sem acentos, números, hífen ou sublinhado; inicie com letra ou número.")
    source = source.expanduser().resolve(strict=True)
    if source.suffix.lower() != ".webp" or source.stem.lower().endswith("-thumb"):
        raise ValueError("Informe o original .webp, e não a miniatura -thumb.webp.")
    data, image = read_webp(source)
    if len(data) > 32 * 1024 * 1024:
        raise ValueError("O original excede o limite de 32 MiB aceito pelo app.")
    stem = unicodedata.normalize("NFKD", source.stem).encode("ascii", "ignore").decode().lower()
    filename_stem = re.sub(r"[^a-z0-9_-]+", "-", stem).strip("-_")[:58]
    if not filename_stem:
        raise ValueError("O nome da imagem deve conter letras ou números.")
    filename = filename_stem + ".webp"
    thumb_name = filename_stem + "-thumb.webp"
    catalog_path = directory / "catalog.json"
    catalog = json.loads(catalog_path.read_text()) if catalog_path.exists() else {"version": 1, "images": []}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("images"), list):
        raise ValueError("O catálogo existente não possui uma lista images válida.")
    # Atualiza pela URL; impede que o ID informado duplique outra entrada.
    matches = [item for item in catalog["images"] if item.get("url") == filename]
    if len(matches) > 1:
        raise ValueError(f"Há entradas duplicadas no catálogo para {filename}.")
    existing = matches[0] if matches else None
    if any(item is not existing and item.get("id") == image_id for item in catalog["images"]):
        raise ValueError(f"O ID {image_id} já pertence a outra imagem no catálogo.")
    thumbnail = source.with_name(source.stem + "-thumb" + source.suffix)
    if thumbnail.exists():
        thumb_data, _ = read_webp(thumbnail)
        thumb_action = "copiada"
    else:
        image.thumbnail((480, 480), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        image.save(buffer, "WEBP", quality=85, method=6)
        thumb_data = buffer.getvalue()
        thumb_action = "gerada"
    # Reabre o original: a criação da miniatura não altera suas dimensões no catálogo.
    with Image.open(io.BytesIO(data)) as original:
        width, height = original.size
    entry = dict(existing) if existing else {}
    entry.update(id=image_id, title=title, description=description)
    entry.update(thumbnail=thumb_name, url=filename, width=width, height=height,
                 sizeBytes=len(data), sha256=hashlib.sha256(data).hexdigest())
    if existing is None:
        catalog["images"].append(entry)
    else:
        catalog["images"][catalog["images"].index(existing)] = entry
    catalog_data = (json.dumps(catalog, ensure_ascii=False, indent=2) + "\n").encode()
    if len(catalog_data) > 1024 * 1024:
        raise ValueError("O catálogo excederia o limite de 1 MiB aceito pelo app.")
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write(directory / filename, data)
    atomic_write(directory / thumb_name, thumb_data)
    atomic_write(catalog_path, catalog_data)
    print(f"{'Atualizado' if existing else 'Adicionado'}: {filename} ({width} × {height}, {len(data)} bytes)")
    print(f"Miniatura {thumb_action}: {thumb_name}")
    print(f"Catálogo: {catalog_path}")
    print("Título e descrição podem ser editados no catalog.json. Nenhuma publicação foi realizada.")


def main():
    parser = argparse.ArgumentParser(description="Copia um fundo WebP e sua miniatura e atualiza o catálogo do Emet.")
    parser.add_argument("imagem", type=Path, help="caminho do original .webp")
    parser.add_argument("--title", required=True, help="título do fundo")
    parser.add_argument("--description", required=True, help="descrição do fundo")
    parser.add_argument("--id", required=True, dest="image_id", help="identificador único aceito pelo app")
    args = parser.parse_args()
    try:
        add_background(args.imagem, ROOT / "assets" / "video-backgrounds", args.title, args.description, args.image_id)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        parser.exit(1, f"Erro: {error}\n")


if __name__ == "__main__":
    main()
