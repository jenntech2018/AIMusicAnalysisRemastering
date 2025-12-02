from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from .models import Track, AIAnalysis, Vote
from ai_music.generator import models
from .ai_utils import run_ai_analysis


def run_ai_analysis(audio_file):
    # TODO: Replace with actual AI call
    return "This is placeholder feedback for your track."

@login_required
def upload_track(request):
    if request.method == "POST":
        title = request.POST.get("title")
        audio_file = request.FILES["audio_file"]
        track = Track.objects.create(uploader=request.user, title=title, audio_file=audio_file)
        
        # Trigger AI analysis (could be async via Celery)
        feedback = run_ai_analysis(audio_file)  # placeholder function
        AIAnalysis.objects.create(track=track, feedback=feedback)
        
        return redirect("track_detail", track_id=track.id)
    return render(request, "upload.html")

def track_list(request):
    tracks = Track.objects.all().order_by("-uploaded_at")
    return render(request, "track_list.html", {"tracks": tracks})

@login_required
def track_detail(request, track_id):
    track = get_object_or_404(Track, id=track_id)
    context = {"track": track}
    if track.uploader == request.user:
        context["analysis"] = getattr(track, "analysis", None)
    return render(request, "track_detail.html", context)

@login_required
def vote_track(request, track_id):
    track = get_object_or_404(Track, id=track_id)
    value = int(request.POST.get("value"))
    
    # Prevent duplicate votes per user
    vote, created = Vote.objects.update_or_create(
        track=track, voter=request.user,
        defaults={"value": value}
    )
    
    vote_count = track.votes.aggregate(total=models.Sum("value"))["total"] or 0
    return JsonResponse({"vote_count": vote_count})