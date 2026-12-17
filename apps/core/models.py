from django.db import models


class SiteBanner(models.Model):
    message = models.CharField(max_length=220)
    url = models.CharField(max_length=200, blank=True, default="")
    is_active = models.BooleanField(default=False, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def save(self, *args, **kwargs) -> None:
        raw = (self.url or "").strip()
        if raw and not (raw.startswith("/") or raw.startswith("https://") or raw.startswith("http://")):
            self.url = ""
        else:
            self.url = raw
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.message[:60]
