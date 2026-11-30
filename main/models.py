import uuid
from django.db import models
from django.utils import timezone
from django.contrib.auth.models import User


class Experience(models.Model):
    EXPERIENCE_CHOICES = [
        ('internship', 'Internship'),
        ('research', 'Research'),
        ('volunteer', 'Volunteer'),
        ('part-time', 'Part-Time'),
        ('full-time', 'Full-Time'),
        ('freelance', 'Freelance'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField()
    category = models.CharField(max_length=20, choices=EXPERIENCE_CHOICES, default='full-time')
    thumbnail = models.URLField(blank=True, null=True)
    # default (bukan auto_now_add) agar tanggal mulai bisa diisi dari form/API;
    # jika tidak diisi tetap otomatis memakai waktu sekarang.
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(blank=True, null=True)

    def __str__(self):
        return self.title

    @property
    def is_ongoing(self):
        return self.ended_at is None

class Achievement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    issuer = models.CharField(max_length=255)
    year = models.IntegerField()
    description = models.TextField(blank=True)
    starred_by = models.ManyToManyField(
        User, related_name="starred_achievements", blank=True
    )

    def __str__(self):
        return self.name
