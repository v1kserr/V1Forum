from io import BytesIO
import uuid

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_DIMENSION = 4096
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


def process_avatar_upload(uploaded_file) -> ContentFile:
    """
    Validates an uploaded avatar image, prevents decompression bombs and SVG/XSS polyglots,
    crops to 256x256, strips metadata, and re-encodes as clean WebP with a random filename.
    """
    if uploaded_file.size > MAX_AVATAR_BYTES:
        raise ValidationError("Размер аватара не должен превышать 2 МБ.")

    raw_bytes = uploaded_file.read()
    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise ValidationError("Допустимы только изображения PNG, JPEG или WebP.")
            w, h = probe.size
            if w <= 0 or h <= 0 or w > MAX_DIMENSION or h > MAX_DIMENSION:
                raise ValidationError("Разрешение изображения не должно превышать 4096x4096 пикселей.")
            probe.verify()

        with Image.open(BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            mode = "RGBA" if img.mode in ("RGBA", "LA", "P") else "RGB"
            img = img.convert(mode)
            fitted = ImageOps.fit(img, (256, 256), method=Image.Resampling.LANCZOS)
            out = BytesIO()
            fitted.save(out, format="WEBP", quality=88, method=6)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Не удалось обработать файл как корректное изображение.") from exc

    return ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}.webp")
