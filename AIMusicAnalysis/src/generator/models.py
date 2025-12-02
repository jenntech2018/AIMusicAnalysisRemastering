# models.py
from django.db import models
from django.contrib.auth.models import User

class Track(models.Model):
    id = models.AutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)

    # main audio input options
    audio_file = models.FileField(upload_to="uploads/", null=True, blank=True)
    master_file = models.FileField(upload_to="masters/", null=True, blank=True)
    link = models.URLField(null=True, blank=True)

    source_type = models.CharField(
        max_length=10,
        choices=[("upload", "Uploaded File"), ("link", "External Link")],
        default="upload",
    )

    status = models.CharField(
        max_length=20,
        choices=[
            ("pending", "Pending"),
            ("processing", "Processing"),
            ("done", "Done"),
            ("error", "Error"),
        ],
        default="pending"
    )

    # analysis JSON blob (rms, centroid, waveform, feedback, etc)
    analysis = models.JSONField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        user = self.user.username if self.user else "Unknown"
        return f"Track {self.id} by {user}"

    # ---------- CRITICAL ----------
    # Celery uses this to locate the audio file
    def get_audio_path(self):
        """
        Returns the absolute path to the audio file if uploaded.
        """
        if not self.audio_file:
            return None
        return self.audio_file.path
