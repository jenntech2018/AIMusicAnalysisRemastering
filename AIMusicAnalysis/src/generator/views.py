# generator/views.py
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from .models import Track
from workers.tasks import analyze_track_task
from generator.utils import celery_available
from pipeline.analyze_track import score_track

@login_required
def dashboard_view(request):
    if request.method == "POST":
        audio_file = request.FILES.get("audio_file")

        if not audio_file:
            messages.error(request, "Please upload an audio file.")
            return redirect("dashboard")

        # create track with upload only
        track = Track.objects.create(
            user=request.user,
            audio_file=audio_file,
            source_type="upload",
            status="pending",
        )

        if celery_available():
            track.status = "queued"
            track.save()
            analyze_track_task.delay(track.id)
        else:
            # fallback synchronous processing
            track.status = "processing"
            track.save()
            try:
                from pipeline.analyze_track import analyze_track
                result = analyze_track(track.audio_file.path)
                track.analysis = result
                track.status = "done"
            except Exception as e:
                track.analysis = {"error": str(e)}
                track.status = "error"
            track.save()

        return redirect("track_detail", track_id=track.id)

    tracks = Track.objects.filter(user=request.user).order_by("-created_at")
    return render(request, "dashboard.html", {"tracks": tracks})

@login_required
def track_detail(request, track_id):
    track = get_object_or_404(Track, id=track_id)

    # debug prints (safe)
    print("TRACK audio_file:", bool(track.audio_file), getattr(track.audio_file, "url", None))

    analysis = track.analysis or {}
    score = score_track(analysis) if analysis else 0
    ai_feedback = analysis.get("feedback", "Analysis pending...") if analysis else "Processing..."

    ctx = {
        "track": track,
        "score": score,
        "ai_feedback": ai_feedback,
        "waveform": analysis.get("waveform", []) if analysis else [],
        "rms": analysis.get("rms_over_time", []) if analysis else [],
        "spectral_centroid": analysis.get("centroid_over_time", []) if analysis else [],
    }

    return render(request, "track_detail.html", ctx)

def rankings_page(request):
    tracks = Track.objects.filter(status="done")
    ranked = sorted(tracks, key=lambda t: score_track(t.analysis or {}), reverse=True)
    return render(request, "rankings.html", {"tracks": ranked})

def rankings_data(request):
    tracks = Track.objects.all()
    ranked = sorted(tracks, key=lambda t: score_track(t.analysis or {}), reverse=True)
    data = [
        {
            "id": t.id,
            "name": (t.audio_file.name if t.audio_file else ""),
            "score": score_track(t.analysis or {}),
            "source": t.source_type,
            "created_at": t.created_at.isoformat(),
        }
        for t in ranked
    ]
    return JsonResponse({"tracks": data})
