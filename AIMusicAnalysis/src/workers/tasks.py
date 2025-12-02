# workers/tasks.py
from celery import shared_task
from django.conf import settings
from django.core.files import File
from generator.models import Track
import os

@shared_task(bind=True)
def analyze_track_task(self, track_id):
    """
    1) Load track
    2) Run analysis (pipeline.analyze_track.analyze_track)
    3) Save analysis to track.analysis and status
    4) Optionally run auto_master and attach master_file
    """
    try:
        track = Track.objects.get(id=track_id)
    except Track.DoesNotExist:
        return {"error": "Track not found"}

    # import heavy modules lazily
    from pipeline.analyze_track import analyze_track
    from pipeline import master as master_module  # pipeline.master.auto_master

    # ensure audio exists
    if not track.audio_file:
        track.status = "error"
        track.analysis = {"error": "No audio file attached"}
        track.save()
        return {"error": "No audio file"}

    track.status = "processing"
    track.save()

    try:
        # analyze
        result = analyze_track(track.audio_file.path)
        track.analysis = result
        track.status = "done"
        track.save()
    except Exception as e:
        track.analysis = {"error": str(e)}
        track.status = "error"
        track.save()
        return {"error": str(e)}

    # Attempt auto mastering (non-fatal)
    try:
        input_path = track.audio_file.path
        base, ext = os.path.splitext(os.path.basename(input_path))
        output_fname = f"{base}_mastered{ext}"
        output_path = os.path.join(settings.MEDIA_ROOT, "masters", output_fname)
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        # call pipeline.master.auto_master (may use pedalboard)
        master_module.auto_master(input_path, output_path, result)

        # attach as FileField (relative path -> media storage)
        # Save with open file handle
        with open(output_path, "rb") as f:
            django_file = File(f)
            # Save to master_file field
            track.master_file.save(f"masters/{output_fname}", django_file, save=True)

    except Exception as e:
        # log but do not overwrite analysis
        print("Auto mastering failed:", e)

    return {"ok": True}
