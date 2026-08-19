"""File upload / list / download / delete endpoints (Phase 2 files tool)."""

import os
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from files.models import File
from files.uploaders import validate_file, sanitize_filename, get_max_file_size


class FileUploadView(APIView):
    """POST /api/files/ - upload a file (multipart form-data, field 'file')."""

    def post(self, request):
        upload = request.FILES.get("file")
        if not upload:
            return Response(
                {"error": "no file provided (field name 'file')"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = upload.read()
        valid, reason = validate_file(data, upload.name)
        if not valid:
            return Response(
                {"error": reason}, status=status.HTTP_400_BAD_REQUEST
            )

        safe_name = sanitize_filename(upload.name)
        name, ext = os.path.splitext(safe_name)
        ext = ext.lower()[:16]
        user_dir = Path(settings.MEDIA_ROOT) / f"user_{request.user.id}"
        user_dir.mkdir(parents=True, exist_ok=True)

        import time as time_mod

        stored = f"user_{request.user.id}/{int(time_mod.time() * 1000)}_{name}{ext}"
        full_path = Path(settings.MEDIA_ROOT) / stored
        with open(full_path, "wb") as fh:
            fh.write(data)

        file = File.objects.create(
            user=request.user,
            original_name=safe_name,
            stored_path=stored,
            size=len(data),
            mime=upload.content_type or "",
            ext=ext.lstrip("."),
        )
        return Response(
            {
                "id": file.id,
                "name": file.original_name,
                "size": file.size,
                "ext": file.ext,
                "uploaded_at": file.uploaded_at.isoformat(),
                "download_url": f"/api/files/{file.id}/download/",
            },
            status=status.HTTP_201_CREATED,
        )


class FileListView(APIView):
    """GET /api/files/ - list the authenticated user's files."""

    def get(self, request):
        files = File.objects.filter(user=request.user, deleted=False)
        return Response(
            {
                "files": [
                    {
                        "id": f.id,
                        "name": f.original_name,
                        "size": f.size,
                        "ext": f.ext,
                        "uploaded_at": f.uploaded_at.isoformat(),
                        "download_url": f"/api/files/{f.id}/download/",
                    }
                    for f in files
                ]
            }
        )


class FileDownloadView(APIView):
    """GET /api/files/<id>/download/ - download a user's file."""

    def get(self, request, pk):
        try:
            file = File.objects.get(pk=pk, user=request.user, deleted=False)
        except File.DoesNotExist:
            raise Http404("File not found")
        path = Path(settings.MEDIA_ROOT) / file.stored_path
        if not path.exists():
            raise Http404("File not found on disk")
        response = FileResponse(
            open(path, "rb"), content_type=file.mime or "application/octet-stream"
        )
        response["Content-Disposition"] = (
            f'attachment; filename="{file.original_name}"'
        )
        return response


class FileDeleteView(APIView):
    """DELETE /api/files/<id>/ - soft-delete a user's file."""

    def delete(self, request, pk):
        try:
            file = File.objects.get(pk=pk, user=request.user, deleted=False)
        except File.DoesNotExist:
            raise Http404("File not found")
        file.deleted = True
        file.save()
        return Response({"deleted": True})